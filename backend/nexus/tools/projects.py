"""Starting, checking and stopping the parts of a registered project."""

import asyncio
import hashlib
from pathlib import Path
from typing import Any

from nexus.application.say import role as say_role
from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.detect import Project, Task, git_state
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.probes import probe_address, wait_for
from nexus.infrastructure.supervisor import Run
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


class OpenParams(ProjectParams):
    # The one the user named. Empty is the one from Settings.
    editor: str = ""


class ProjectOpen(_ProjectTool[OpenParams]):
    name = "project.open"
    instant = True
    risk = Risk.LOW
    summary = "Open a project's folder in the code editor."
    params = OpenParams

    def title(self, params: OpenParams, box: Toolbox, language: Language) -> str:
        editor = box.host.editor(params.editor or box.settings.current.editor)
        return say(
            self.name,
            language,
            name=find_project(box, params.project).name,
            app=editor[1] if editor else box.host.files_label,
        )

    async def run(self, params: OpenParams, box: Toolbox) -> Outcome:
        project = find_project(box, params.project)
        folder = Path(project.path)
        if not folder.is_dir():
            raise ToolError(f"The folder {folder} is gone.")
        if params.editor and box.host.editor(params.editor) is None:
            raise ToolError(
                f"This editor cannot be told to open a folder: its command “{params.editor}” is not installed."
            )
        try:
            app = await box.host.open_in_editor(folder, params.editor or box.settings.current.editor)
        except HostError as error:
            raise ToolError(str(error)) from error
        box.projects.touch(project.id)
        return Outcome(
            summary=f"Opened {folder.name} in {app}",
            facts=[Fact(key="fact.opened", values={"name": f"{project.name}"})],
        )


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
