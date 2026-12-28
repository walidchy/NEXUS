"""Starting, checking and stopping the parts of a registered project."""

import asyncio
import contextlib
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import Field

from nexus.application.projects import discover
from nexus.application.say import role as say_role
from nexus.application.say import say
from nexus.domain.language.known import PROGRAMS
from nexus.domain.language.names import Named, Names
from nexus.domain.language.text import fold, keys
from nexus.domain.language.types import Kind, Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.detect import Project, Task, git_state, read_project
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.probes import probe_address, wait_for
from nexus.infrastructure.supervisor import Run
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


class ProjectParams(Params):
    project: str


class TaskParams(Params):
    project: str
    role: str


def find_project(box: Toolbox, id: str) -> Project:
    project = box.projects.get(id)
    if project is None:
        raise ToolError("This project is not registered any more.")
    return project


def find_task(box: Toolbox, params: TaskParams) -> tuple[Project, Task]:
    project = find_project(box, params.project)
    task = project.task(params.role)
    if task is None:
        raise ToolError(
            f"{project.name} has no {params.role} that NEXUS knows how to start.",
            hint=f"edit-project:{project.id}",
        )
    return project, task


class _ProjectTool[P: ProjectParams](Tool[P]):
    def available(self, box: Toolbox) -> bool:
        return bool(box.projects.all())

    def scope(self, params: P, box: Toolbox) -> Scope:
        project = find_project(box, params.project)
        return Scope(key=f"project:{project.id}", label=project.path)


class _TaskTool(Tool[TaskParams]):
    params = TaskParams

    def available(self, box: Toolbox) -> bool:
        return bool(box.projects.all())

    def title(self, params: TaskParams, box: Toolbox, language: Language) -> str:
        project = find_project(box, params.project)
        return say(self.name, language, role=say_role(params.role, language), name=project.name)

    def scope(self, params: TaskParams, box: Toolbox) -> Scope:
        """The command is part of the scope: if the manifest changes, NEXUS asks again."""
        project, task = find_task(box, params)
        command = hashlib.sha256("\0".join((*task.argv, task.folder)).encode()).hexdigest()[:16]
        shown = " ".join([Path(task.argv[0]).name, *task.argv[1:]])
        return Scope(
            key=f"task:{project.id}:{params.role}:{command}",
            label=f"{shown} in {Path(task.folder).name}",
        )


def _fact(project: Project, run: Run) -> Fact:
    values = {"role": run.role, "name": project.name}
    return (
        Fact(key="fact.task", values={**values, "port": run.port})
        if run.port
        else Fact(key="fact.task_alive", values=values)
    )


class TaskStart(_TaskTool):
    offered = True
    name = "task.start"
    risk = Risk.LOW
    summary = "Start a part of a project with the command from its own manifest."
    limit = 20.0

    async def satisfied(self, params: TaskParams, box: Toolbox) -> Outcome | None:
        project = find_project(box, params.project)
        run = box.supervisor.find(params.project, params.role)
        if run is None:
            return None
        return Outcome(
            summary=f"Already running as process {run.process.pid}",
            facts=[_fact(project, run)],
            data={"run": run.id, "port": run.port},
        )

    async def run(self, params: TaskParams, box: Toolbox) -> Outcome:
        project, task = find_task(box, params)
        folder = Path(task.folder)
        if not folder.is_dir():
            raise ToolError(f"The folder {folder} is gone.")
        if (
            (folder / "package.json").is_file()
            and not (folder / "node_modules").is_dir()
            and not (folder.parent / "node_modules").is_dir()
        ):
            raise ToolError(
                f"The packages of {project.name} are not installed. NEXUS does not install packages for you.",
                hint=f"Run the install command in {folder} first.",
            )
        holder = next(
            (port for port in await asyncio.to_thread(box.monitor.machine.ports) if port.port == task.port),
            None,
        )
        if holder:
            raise ToolError(
                f"Port {task.port} is already used by {holder.process or 'another program'}.",
                hint=f"port:{task.port}",
            )
        try:
            run = await box.supervisor.start(
                project.id, params.role, f"{project.name} {params.role}", task.argv, folder
            )
        except HostError as error:
            raise ToolError(str(error)) from error
        box.projects.touch(project.id)
        return Outcome(summary=f"Started process {run.process.pid}", data={"run": run.id, "port": task.port})

    async def verify(self, params: TaskParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        project, task = find_task(box, params)
        run = box.supervisor.get(outcome.data["run"])
        assert run is not None
        if params.role == "worker":
            await asyncio.sleep(1.5)
            outcome.facts.append(_fact(project, run))
            return [_alive(run)]

        async def listening() -> Evidence:
            if not run.alive:
                return _alive(run)
            ports = await asyncio.to_thread(run.listening)
            port = task.port if task.port in ports else (ports[0] if ports else None)
            if port is None:
                return Evidence(ok=False, label="No port is open yet", detail=run.tail(3))
            run.port = port
            return Evidence(ok=True, label=f"Process {run.process.pid} listens on port {port}")

        seen = await wait_for(lambda: _until_dead(listening, run), limit=75)
        evidence = [seen]
        if seen.ok and run.port:
            evidence.append(await wait_for(lambda: probe_address(f"http://127.0.0.1:{run.port}/"), limit=20))
            # A server that only answers on a deeper path still proves itself with its open port.
            evidence[-1].ok = evidence[-1].ok or run.alive
            outcome.data["port"] = run.port
            outcome.facts.append(_fact(project, run))
        return evidence


def _alive(run: Run) -> Evidence:
    if run.alive:
        return Evidence(ok=True, label=f"Process {run.process.pid} is running")
    return Evidence(ok=False, label=f"The program ended with code {run.process.returncode}", detail=run.tail(12))


async def _until_dead(check: Any, run: Run) -> Evidence:
    """Stop waiting as soon as the program has ended."""
    seen: Evidence = await check()
    if not seen.ok and not run.alive:
        raise ToolError(f"It ended with code {run.process.returncode}.", hint=run.tail(12) or None)
    return seen


class TaskCheck(_TaskTool):
    name = "task.check"
    risk = Risk.READ_ONLY
    summary = "Check whether a part of a project is running and answering."

    async def run(self, params: TaskParams, box: Toolbox) -> Outcome:
        project, task = find_task(box, params)
        run = box.supervisor.find(params.project, params.role)
        if run:
            return Outcome(
                summary=f"Running as process {run.process.pid}",
                facts=[_fact(project, run)],
                data={"run": run.id, "port": run.port},
            )
        if task.port:
            seen = await probe_address(f"http://127.0.0.1:{task.port}/")
            if seen.ok:
                fact = Fact(
                    key="fact.task",
                    values={"role": params.role, "name": project.name, "port": task.port},
                )
                return Outcome(
                    summary=f"{seen.label}, started outside NEXUS",
                    facts=[fact],
                    data={"port": task.port},
                )
        raise ToolError(
            f"The {params.role} of {project.name} is not running.",
            hint=f"start:{project.id}:{params.role}",
        )


class TaskStop(_TaskTool):
    offered = True
    name = "task.stop"
    risk = Risk.LOW
    summary = "Stop a part of a project that NEXUS started."

    async def satisfied(self, params: TaskParams, box: Toolbox) -> Outcome | None:
        if box.supervisor.find(params.project, params.role):
            return None
        project = find_project(box, params.project)
        return Outcome(
            summary="NEXUS is not running it",
            facts=[Fact(key="fact.stopped", values={"name": f"{project.name} {params.role}"})],
        )

    async def run(self, params: TaskParams, box: Toolbox) -> Outcome:
        project = find_project(box, params.project)
        run = box.supervisor.find(params.project, params.role)
        assert run is not None
        port = run.port
        await box.supervisor.stop(run)
        return Outcome(
            summary=f"Stopped process {run.process.pid}",
            facts=[Fact(key="fact.stopped", values={"name": f"{project.name} {params.role}"})],
            data={"run": run.id, "port": port},
        )

    async def verify(self, params: TaskParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        run = box.supervisor.get(outcome.data.get("run", ""))
        gone = run is None or not run.alive
        return [Evidence(ok=gone, label="The process has ended" if gone else "The process is still there")]


class NoParams(Params):
    pass


class TaskStopAll(Tool[NoParams]):
    name = "task.stop_all"
    risk = Risk.LOW
    summary = "Stop every program that NEXUS started."
    params = NoParams

    def title(self, params: NoParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: NoParams, box: Toolbox) -> Scope:
        living = [run.label for run in box.supervisor.runs if run.alive]
        return Scope(key="tasks:own", label=", ".join(living) or "Nothing is running")

    async def run(self, params: NoParams, box: Toolbox) -> Outcome:
        stopped = await box.supervisor.stop_all()
        return Outcome(
            summary=f"Stopped {len(stopped)} programs" if stopped else "Nothing was running",
            facts=[Fact(key="fact.stopped", values={"name": run.label}) for run in stopped],
        )

    async def verify(self, params: NoParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        left = [run.label for run in box.supervisor.runs if run.alive]
        return [
            Evidence(
                ok=not left,
                label="Nothing NEXUS started is running" if not left else f"Still running: {', '.join(left)}",
            )
        ]


class TaskTest(_TaskTool):
    offered = True
    name = "task.test"
    risk = Risk.LOW
    summary = "Run a project's own test command and report the result."
    limit = 900.0

    def title(self, params: TaskParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=find_project(box, params.project).name)

    async def run(self, params: TaskParams, box: Toolbox) -> Outcome:
        project, task = find_task(box, params)
        run = await box.supervisor.start(project.id, "tests", f"{project.name} tests", task.argv, Path(task.folder))
        code = await run.process.wait()
        if run.reader:
            await run.reader
        last = next((line for line in reversed(run.log) if line.strip()), "")
        if code != 0:
            raise ToolError(f"The tests failed with code {code}. {last}", hint=run.tail(40))
        return Outcome(summary=last[:160] or "The tests passed", data={"run": run.id, "exit_code": code})

    async def verify(self, params: TaskParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        return [
            Evidence(
                ok=outcome.data["exit_code"] == 0,
                label="The test command ended with code 0",
                detail=outcome.summary,
            )
        ]


class OpenParams(Params):
    project: str = Field(
        default="", description="its id or its name, or the path of any folder or file. Empty: the one used last"
    )
    # Empty is the one from Settings.
    editor: str = Field(default="", description="the editor the user named, like Cursor. Else empty")


@dataclass(frozen=True, slots=True)
class _Place:
    """What is to be opened, with the project it is, if NEXUS knows it as one."""

    path: Path
    project: Project | None = None

    @property
    def name(self) -> str:
        return self.project.name if self.project else self.path.name


def _place(said: str, box: Toolbox) -> _Place:
    """The project or the folder behind what was said."""
    said, projects = said.strip().strip("\"'"), box.projects.all()
    if not said:
        if not projects:
            raise ToolError("No project is known here yet. Ask the user for its folder.")
        return _Place(Path(projects[0].path), projects[0])
    if exact := next((project for project in projects if said in (project.id, project.path)), None):
        return _Place(Path(exact.path), exact)
    if re.search(r"[\\/]|^~", said):
        path = box.places.locate(said)
        if not path.exists():
            raise ToolError(f"{path} does not exist.")
        return _Place(path, next((project for project in projects if Path(project.path) == path), None))
    known = {project.id: project for project in projects}
    names = Names(Named.of(Kind.PROJECT, one.id, one.name, [one.id, Path(one.path).name]) for one in projects)
    fits = [_Place(Path(one.path), one) for match in names.matches(list(keys(said))) for one in [known[match.named.id]]]
    fits = (
        fits or [_Place(path) for path in box.places.named(said)] or [_Place(path) for path in _beside(said, projects)]
    )
    if not fits:
        there = ", ".join(project.name for project in projects[:8])
        raise ToolError(
            f"No project or folder called “{said}” was found."
            + (f" Projects here: {there}." if there else "")
            + " files_find looks for it by its name."
        )
    if len(fits) > 1:
        raise ToolError(f"Several fit “{said}”: " + ", ".join(str(one.path) for one in fits[:5]) + ". Give one path.")
    return fits[0]


def _beside(said: str, projects: list[Project]) -> list[Path]:
    """A folder of this name next to the projects that are known: whoever keeps one there keeps others there."""
    wanted, found = fold(said).replace(" ", "-"), list[Path]()
    for parent in dict.fromkeys(Path(project.path).parent for project in projects):
        with contextlib.suppress(OSError):
            found += [
                entry for entry in parent.iterdir() if entry.is_dir() and fold(entry.name).replace(" ", "-") == wanted
            ]
    return found


class ProjectOpen(Tool[OpenParams]):
    name = "project.open"
    instant = True
    risk = Risk.LOW
    summary = (
        "Open a project, a folder or a file in the user's code editor (VS Code, Cursor). It says where the project is "
        "and what it is made of: to go on with it, use that folder with files_read, files_edit and shell_run."
    )
    params = OpenParams
    offered = True

    def title(self, params: OpenParams, box: Toolbox, language: Language) -> str:
        editor = box.host.editor(_editor(params.editor) or box.settings.current.editor)
        try:
            name = _place(params.project, box).name
        except (ToolError, Forbidden):
            name = params.project or "?"
        return say(self.name, language, name=name, app=editor[1] if editor else box.host.files_label)

    def scope(self, params: OpenParams, box: Toolbox) -> Scope:
        try:
            place = _place(params.project, box)
        except (ToolError, Forbidden) as error:
            forbidden = str(error) if isinstance(error, Forbidden) else None
            return Scope(key=f"folder:{params.project}", label=params.project, forbidden=forbidden)
        key = f"project:{place.project.id}" if place.project else f"folder:{place.path}"
        return Scope(key=key, label=str(place.path))

    async def run(self, params: OpenParams, box: Toolbox) -> Outcome:
        try:
            place = _place(params.project, box)
        except ToolError:
            # It may have been opened in the editor a minute ago.
            if not await asyncio.to_thread(discover, box.projects):
                raise
            place = _place(params.project, box)
        if not place.path.exists():
            raise ToolError(f"The folder {place.path} is gone.")
        wanted = _editor(params.editor)
        if wanted and await asyncio.to_thread(box.host.editor, wanted) is None:
            raise ToolError(f"{params.editor} was not found on this computer, or it cannot be told to open a folder.")
        try:
            app = await box.host.open_in_editor(place.path, wanted or box.settings.current.editor)
        except HostError as error:
            raise ToolError(str(error)) from error
        if place.project:
            box.projects.touch(place.project.id)
        project = place.project or (read_project(place.path) if place.path.is_dir() else None)
        return Outcome(
            summary=f"Opened {place.path.name} in {app}",
            facts=[Fact(key="fact.opened_in", values={"name": place.name, "app": app})],
            data={"path": str(place.path)},
            told=f"{place.path} is open in {app}.{_made_of(project)}",
        )


def _editor(named: str) -> str:
    """The word that starts the editor a person named: `code` for “VS Code”."""
    found = next((match.named.id for match in _EDITORS.matches(list(keys(named)))), "") if named.strip() else ""
    return found or named.strip()


_EDITORS = Names(
    Named.of(Kind.APP, program.id, program.name, program.also) for program in PROGRAMS if program.role == "editor"
)


def _made_of(project: Project | None) -> str:
    """What somebody who goes on working in it has to know."""
    if project is None:
        return ""
    parts = [f" It is made with {', '.join(project.stack)}."] if project.stack else []
    for task in project.tasks:
        where = Path(task.folder).name if Path(task.folder) != Path(project.path) else "its folder"
        parts.append(
            f" Its {task.role} starts with `{' '.join([Path(task.argv[0]).stem, *task.argv[1:]])}` in {where}."
        )
    return "".join(parts)


class ProjectStatus(_ProjectTool[ProjectParams]):
    offered = True
    name = "project.status"
    risk = Risk.READ_ONLY
    summary = "Read a project's Git state, needs and running parts."
    params = ProjectParams

    def title(self, params: ProjectParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=find_project(box, params.project).name)

    async def run(self, params: ProjectParams, box: Toolbox) -> Outcome:
        project = find_project(box, params.project)
        state = await asyncio.to_thread(git_state, Path(project.path))
        running = [
            run.view().model_dump(mode="json") for run in box.supervisor.runs if run.alive and run.project == project.id
        ]
        changes = state["changes"]
        summary = (
            f"On {state['branch']}, " + (f"{changes} uncommitted files" if changes else "nothing to commit")
            if state["branch"]
            else "Not a Git repository"
        )
        fact = Fact(
            key="fact.project",
            values={
                "name": project.name,
                "branch": state["branch"] or "–",
                "changes": changes,
                "running": len(running),
            },
        )
        return Outcome(
            summary=summary,
            facts=[fact],
            data={"project": project.model_dump(mode="json"), "git": state, "running": running},
        )
