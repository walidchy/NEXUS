"""A command line, and a few lines of Python: the two tools that run what a model wrote.

Neither is free to do anything. The line is read before it runs (`security/commands.py`): what reaches
for keys or for the system's defences never runs, what deletes, sends or reconfigures waits for a yes
in every access level, and after a web page was read in the same task every line waits for one. The
program runs as the user, without a console, with its output captured, and ends with its whole tree
when its time is up or when the task is cancelled.
"""

import ast
import asyncio
import contextlib
import importlib.util
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import ClassVar

from pydantic import ConfigDict, Field

from nexus.application.say import say
from nexus.domain.clock import now
from nexus.domain.language.request import wants_a_push
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.supervisor import Run
from nexus.security.commands import Rating, only_pushes, rate, rate_script
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.security.redaction import redact
from nexus.tools.base import Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.powershell import for_powershell

# What a model reads of the output: its beginning and its end. The middle of a long build says little.
_HEAD, _TAIL = 1500, 4500
# How long a program that keeps running is watched before NEXUS says that it runs.
_SETTLE = 4.0
# So that a program never waits for an answer nobody can type, and writes text a model can read.
_QUIET = {
    "NO_COLOR": "1",
    "FORCE_COLOR": "0",
    "TERM": "dumb",
    "PAGER": "cat",
    "GIT_PAGER": "cat",
    "GIT_TERMINAL_PROMPT": "0",
    "PYTHONUTF8": "1",
    "PYTHONIOENCODING": "utf-8",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    "npm_config_yes": "true",
    "npm_config_fund": "false",
    "npm_config_audit": "false",
    "npm_config_update_notifier": "false",
    "CI": "1",
}
# What a program says about a file that is not where it looks. A model that reads only this gives up.
_NOT_THERE = re.compile(
    r"no such file|(?<!command )not found|cannot find the (?:file|path)|does not exist|introuvable|n'existe pas"
    r"|pas (?:été )?trouvé",
    re.I,
)
_FILE = re.compile(r"[\w()-]+(?:\.[\w()-]+)*\.\w{1,5}\b")
_A_TABLE = re.compile(r"[\"']([^\"'\n]+\.(?:csv|tsv|xlsx))[\"']", re.I)
_NO_MODULE = re.compile(r"ModuleNotFoundError: No module named '(\w+)")


def shell_name() -> str:
    return "PowerShell" if sys.platform == "win32" else "bash" if shutil.which("bash") else "sh"


def _argv(command: str) -> tuple[str, ...]:
    if sys.platform == "win32":
        return ("powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", for_powershell(command))
    return (shutil.which("bash") or "/bin/sh", "-c", command)


def _shown(lines: list[str]) -> str:
    text = str(redact("\n".join(lines))).strip()
    if len(text) <= _HEAD + _TAIL:
        return text
    return f"{text[:_HEAD]}\n[… {len(text) - _HEAD - _TAIL} characters left out …]\n{text[-_TAIL:]}"


async def _wait(run: Run, box: Toolbox, seconds: float) -> bool:
    """Whether the program ended in time. A cancelled task takes its program with it."""
    try:
        async with asyncio.timeout(seconds):
            await run.process.wait()
    except TimeoutError:
        return False
    except asyncio.CancelledError:
        await asyncio.shield(box.supervisor.stop(run))
        raise
    if run.reader:
        # The last lines arrive a moment after the program has gone.
        await asyncio.wait([run.reader], timeout=2)
    return True


class ShellParams(Params):
    # A model that may leave out the folder does, also when it was told one, and then says that it went there.
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_max_length=8000,
        json_schema_extra=lambda schema: schema["required"].append("folder"),
    )

    command: str
    # The folder to run it in. Empty is the user's own folder.
    folder: str = ""
    # Seconds before it is stopped.
    timeout: int = Field(default=120, ge=1, le=900)
    # For a server or anything else that keeps running: start it and come back.
    background: bool = False


class ShellRun(Tool[ShellParams]):
    name = "shell.run"
    risk = Risk.SENSITIVE
    spreads = "commands"
    summary = "Run one command line and read its output."
    params = ShellParams
    offered = True
    free = True
    brings = frozenset({"private"})
    limit: ClassVar[float] = 930.0

    def describe(self) -> str:
        return (
            f"Run one {shell_name()} command on this computer and read its output: git, npm, pip, node --version, "
            "python --version, a build, a script that was saved, and whatever no other tool does. "
            "`folder` is where it runs, like Documents. It cannot answer questions, so pass the flags that make a program "
            "not ask (-y, --yes). Set `background` for a server or anything that keeps running."
        )

    def risk_of(self, params: ShellParams) -> Risk:
        return self._rating(params).risk

    def asked_for(self, params: ShellParams, request: str) -> bool:
        return only_pushes(params.command) and wants_a_push(request)

    @staticmethod
    def _rating(params: ShellParams) -> Rating:
        return rate(params.command)

    def title(self, params: ShellParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, command=_brief(params.command))

    def _folder(self, params: ShellParams, box: Toolbox) -> Path:
        return box.places.locate(params.folder or str(box.places.home))

    def scope(self, params: ShellParams, box: Toolbox) -> Scope:
        rating, label = self._rating(params), _brief(params.command, 300)
        try:
            folder = self._folder(params, box)
        except Forbidden as error:
            return Scope(key="shell", label=label, forbidden=str(error))
        forbidden = None
        if rating.risk is Risk.PROHIBITED:
            forbidden = f"NEXUS never runs this: {rating.why}"
        elif box.data_folder and str(box.data_folder).casefold() in params.command.casefold():
            forbidden = "NEXUS does not edit its own records"
        elif rating.risk is Risk.DESTRUCTIVE:
            label = f"{label} — {rating.why}"
        looks = rating.risk is Risk.READ_ONLY
        return Scope(
            key=f"shell:{folder}",
            label=label,
            forbidden=forbidden,
            outside=not looks and not box.places.own(folder),
            within=str(box.places.ground(folder)),
        )

    async def run(self, params: ShellParams, box: Toolbox) -> Outcome:
        folder = self._folder(params, box)
        if not folder.is_dir():
            raise ToolError(f"{folder} is not a folder.")
        began = time.perf_counter()
        try:
            run = await box.supervisor.start(
                "shell", f"{now():%H%M%S}", _brief(params.command, 60), _argv(params.command), folder, _QUIET
            )
        except HostError as error:
            raise ToolError(str(error)) from error
        ended = await _wait(run, box, _SETTLE if params.background else params.timeout)
        took = time.perf_counter() - began
        output = _shown(list(run.log))
        if not ended and params.background:
            return Outcome(
                summary=f"Running in the background ({run.label})",
                data={"run": run.id, "running": True, "output": output[-1500:]},
                told=f"It is running in the background. Its first output:\n{output or '(nothing yet)'}",
            )
        if not ended:
            await box.supervisor.stop(run)
            last = _shown(list(run.log))[-400:]
            raise ToolError(
                f"The command was stopped after {params.timeout} seconds."
                + (f" Its last words: {last}" if last else "")
                + " If it is a server, start it with background set to true."
            )
        code = run.process.returncode or 0
        return Outcome(
            summary=f"Exit code {code} after {took:.1f} s",
            data={"code": code, "seconds": round(took, 1), "output": output[-1500:]},
            told=f"exit code {code}\n{output or '(no output)'}{_what_helps(output, folder, box)}",
        )

    async def verify(self, params: ShellParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        if outcome.data.get("running"):
            run = box.supervisor.get(outcome.data["run"])
            alive = bool(run and run.alive)
            return [Evidence(ok=alive, label="It is still running" if alive else "It stopped right away")]
        code = outcome.data["code"]
        last = outcome.data["output"].strip().splitlines()[-1:] or [""]
        return [
            Evidence(
                ok=code == 0,
                label="The command ended without an error" if code == 0 else f"The command ended with error {code}",
                detail="" if code == 0 else last[0][:300],
            )
        ]


def _what_helps(output: str, folder: Path, box: Toolbox) -> str:
    """What a model cannot know when a program missed something: where it ran, and where that file really is.

    A real model tried four times to find out why `open('notes.txt')` found nothing, and two others gave up.
    """
    if missing := _NO_MODULE.search(output):
        # A real model imported the user's own `calc.py` from another folder, was told to import only what Python has,
        # and wrote the same again.
        if own := [path for path in box.places.named(f"{missing[1]}.py", limit=1) if path.parent != folder]:
            there = own[0].parent
            return f"\n({own[0].name} is in {there}. Call shell_run now, with that as its folder, to run a script that needs it.)"
        return (
            "\n(That library is not here. Call code_run again now, and import only what Python has: csv, json, statistics. "
            "Or call files_read, to see what a table says.)"
        )
    if not _NOT_THERE.search(output):
        return ""
    near = missed(output, box)
    if here := [path.name for path in near if path.parent == folder]:
        return f"\n(It ran in {folder}, and {here[0]} is right there: name it without a folder.)"
    # Told only where the file is, a real model passed on that it was not found. So it is told what to do.
    found = (
        f"There is {' and '.join(map(str, near[:3]))}. Try again now, with that whole path, or in {near[0].parent}."
        if near
        else "files.find says where a file is."
    )
    return f"\n(It ran in {folder}, and paths begin there. {found})"


def missed(text: str, box: Toolbox) -> list[Path]:
    """The files that a text says were not found, where they are in the user's folders."""
    if not _NOT_THERE.search(text):
        return []
    names = list(dict.fromkeys(_FILE.findall(text)))[-3:]
    return [path for name in names for path in box.places.named(name, limit=2)]


def _brief(command: str, length: int = 80) -> str:
    one_line = re.sub(r"\s+", " ", command).strip()
    return one_line if len(one_line) <= length else one_line[: length - 1] + "…"


# -- a few lines of Python -------------------------------------------------------------------------


def _shown_at_the_end(code: str) -> str:
    """The script, with its last line printed if that line is only a value.

    A model that wants to know what `2340 * 0.17` is writes just that, as it would at a prompt. A script
    prints nothing by itself, and a model that reads nothing makes the number up.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    if not tree.body or not isinstance(tree.body[-1], ast.Expr):
        return code
    last = tree.body[-1]
    value = last.value
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "print":
        return code
    lines = code.splitlines()
    before = "\n".join(lines[: last.lineno - 1])
    held = ast.get_source_segment(code, value) or ""
    return f"{before}\n_ = ({held})\nif _ is not None:\n    print(_)\n".lstrip("\n")


def _beyond(code: str) -> set[str]:
    """What a script imports that is not in the standard library."""
    try:
        parts = list(ast.walk(ast.parse(code)))
    except SyntaxError:
        return set()
    names = {alias.name for part in parts if isinstance(part, ast.Import) for alias in part.names}
    names |= {part.module for part in parts if isinstance(part, ast.ImportFrom) and part.module and not part.level}
    return {name.partition(".")[0] for name in names} - sys.stdlib_module_names


async def table_it_cannot_read(code: str, box: Toolbox) -> str:
    """The one table that a script wants to read with pandas, where there is no pandas.

    A small model writes that without being asked twice, reads that the library is missing, and gives up.
    """
    tables = set(_A_TABLE.findall(code))
    if "pandas" not in _beyond(code) or len(tables) != 1 or not re.search(r"\bread_(?:csv|excel|table)\(", code):
        return ""
    python, there = await _python(code, box), False
    if python == sys.executable:
        there = importlib.util.find_spec("pandas") is not None
    elif Path(python).stem != "nexus-python":
        with contextlib.suppress(HostError):
            there = (await box.host.call([python, "-c", "import pandas"], limit=20))[0] == 0
    return "" if there else tables.pop()


async def _python(code: str, box: Toolbox) -> str:
    """Which Python runs this script.

    The installed NEXUS brings one along (`packaging/script.py`), so that a script runs on a computer that has none.
    It knows the standard library. A script that needs more is for the user's own, if there is one.
    """
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("python", "python3", "py") if _beyond(code) else ():
        # On a Windows that has none, `python` is there all the same, and only says where to get it.
        if found := shutil.which(name):
            with contextlib.suppress(HostError):
                ended, said = await box.host.call([found, "--version"], limit=5)
                if ended == 0 and said.startswith("Python 3"):
                    return found
    here = Path(sys.executable)
    return str(here.with_name(f"nexus-python{here.suffix}"))


class CodeParams(Params):
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=40_000)

    code: str
    timeout: int = Field(default=60, ge=1, le=600)


class CodeRun(Tool[CodeParams]):
    name = "code.run"
    risk = Risk.SENSITIVE
    spreads = "commands"
    summary = (
        "Run a short Python script and read what it prints. For arithmetic, dates, counting, or working "
        "through data. It has the standard library (csv, json, statistics) and no pandas. Paths start in the "
        "user's folder, like Documents/sales.csv. The script is not kept: one that the user asks you to write is a "
        "file, made with files.write. Other programs go through shell.run."
    )
    params = CodeParams
    offered = True
    free = True
    limit: ClassVar[float] = 630.0

    def risk_of(self, params: CodeParams) -> Risk:
        risk = rate_script(params.code).risk
        # A script cannot be shown to only look, however harmless it reads.
        return Risk.SENSITIVE if risk is Risk.READ_ONLY else risk

    @staticmethod
    def _scratch(box: Toolbox) -> Path:
        return box.places.folders["documents"] / "NEXUS" / "scratch"

    def title(self, params: CodeParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, lines=len(params.code.strip().splitlines()))

    def scope(self, params: CodeParams, box: Toolbox) -> Scope:
        rating = rate_script(params.code)
        first = _brief(params.code.strip().splitlines()[0] if params.code.strip() else "", 120)
        forbidden = None
        if rating.risk is Risk.PROHIBITED:
            forbidden = f"NEXUS never runs this: {rating.why}"
        elif box.data_folder and str(box.data_folder).casefold() in params.code.casefold():
            forbidden = "NEXUS does not edit its own records"
        label = f"{first} … ({len(params.code.splitlines())} lines)"
        return Scope(
            key="code:python",
            label=f"{label} — {rating.why}" if rating.risk is Risk.DESTRUCTIVE else label,
            forbidden=forbidden,
            within=str(box.places.home),
        )

    async def run(self, params: CodeParams, box: Toolbox) -> Outcome:
        python = await _python(params.code, box)
        scratch = self._scratch(box)
        scratch.mkdir(parents=True, exist_ok=True)
        script = scratch / f"run-{now():%Y%m%d-%H%M%S}-{os.getpid() % 1000}.py"
        script.write_text(_shown_at_the_end(params.code), encoding="utf-8")
        began = time.perf_counter()
        try:
            # In the user's folder, where every other tool begins as well: `Documents/sales.csv` is the same file here.
            home = box.places.home
            run = await box.supervisor.start("code", script.stem, script.name, (python, str(script)), home, _QUIET)
        except HostError as error:
            raise ToolError(str(error)) from error
        try:
            if not await _wait(run, box, params.timeout):
                await box.supervisor.stop(run)
                raise ToolError(f"The script was stopped after {params.timeout} seconds.")
        finally:
            script.unlink(missing_ok=True)
        code, output = run.process.returncode or 0, _shown(list(run.log))
        return Outcome(
            summary=f"Exit code {code} after {time.perf_counter() - began:.1f} s",
            data={"code": code, "output": output[-1500:]},
            told=f"exit code {code}\n{output or '(it printed nothing)'}{_what_helps(output, home, box)}",
        )

    async def verify(self, params: CodeParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        code = outcome.data["code"]
        last = outcome.data["output"].strip().splitlines()[-1:] or [""]
        return [
            Evidence(
                ok=code == 0,
                label="The script ended without an error" if code == 0 else f"The script ended with error {code}",
                detail="" if code == 0 else last[0][:300],
            )
        ]
