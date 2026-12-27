"""A command line, and a few lines of Python: the two tools that run what a model wrote.

Neither is free to do anything. The line is read before it runs (`security/commands.py`): what reaches
for keys or for the system's defences never runs, what deletes, sends or reconfigures waits for a yes
in every access level, and after a web page was read in the same task every line waits for one. The
program runs as the user, without a console, with its output captured, and ends with its whole tree
when its time is up or when the task is cancelled.
"""

import ast
import asyncio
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
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.supervisor import Run
from nexus.security.commands import Rating, rate, rate_script
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.security.redaction import redact
from nexus.tools.base import Outcome, Params, Tool, Toolbox, ToolError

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
_POWERSHELL = "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "


def shell_name() -> str:
    return "PowerShell" if sys.platform == "win32" else "bash" if shutil.which("bash") else "sh"


def _argv(command: str) -> tuple[str, ...]:
    if sys.platform == "win32":
        return ("powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _POWERSHELL + command)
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
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=8000)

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
    summary = "Run one command line and read its output."
    params = ShellParams
    offered = True
    free = True
    brings = frozenset({"private"})
    limit: ClassVar[float] = 930.0

    def describe(self) -> str:
        return (
            f"Run one {shell_name()} command on this computer and read its output and exit code. "
            "`folder` is where it runs. It cannot answer questions, so pass the flags that make a program "
            "not ask (-y, --yes). Set `background` for a server or anything that keeps running."
        )

    def risk_of(self, params: ShellParams) -> Risk:
        return self._rating(params).risk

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
            told=f"exit code {code}\n{output or '(no output)'}",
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


def _python() -> str | None:
    """The user's own Python. The one inside the installed NEXUS only runs NEXUS."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("python", "python3", "py"):
        if found := shutil.which(name):
            return found
    return None


class CodeParams(Params):
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=40_000)

    code: str
    timeout: int = Field(default=60, ge=1, le=600)


class CodeRun(Tool[CodeParams]):
    name = "code.run"
    risk = Risk.SENSITIVE
    summary = (
        "Run a short Python script and read what it prints. For arithmetic, dates, counting, or working "
        "through data. It runs in a scratch folder of its own."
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
        return box.places.home / "Documents" / "NEXUS" / "scratch"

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
        )

    async def run(self, params: CodeParams, box: Toolbox) -> Outcome:
        python = _python()
        if python is None:
            raise ToolError("Python is not installed on this computer, so NEXUS cannot run a script.")
        scratch = self._scratch(box)
        scratch.mkdir(parents=True, exist_ok=True)
        script = scratch / f"run-{now():%Y%m%d-%H%M%S}-{os.getpid() % 1000}.py"
        script.write_text(_shown_at_the_end(params.code), encoding="utf-8")
        began = time.perf_counter()
        try:
            run = await box.supervisor.start("code", script.stem, script.name, (python, str(script)), scratch, _QUIET)
        except HostError as error:
            raise ToolError(str(error)) from error
        try:
            if not await _wait(run, box, params.timeout):
                await box.supervisor.stop(run)
                raise ToolError(f"The script was stopped after {params.timeout} seconds.")
        finally:
            script.unlink(missing_ok=True)
        code, output = run.process.returncode or 0, _shown(list(run.log))
        if code and "FileNotFoundError" in output:
            # A real model tried four times to find out why `open('notes.txt')` found nothing.
            output += (
                "\nThe script runs in a folder of its own. Open the user's files by their full path, "
                f"like {box.places.home / 'Documents' / 'notes.txt'}."
            )
        return Outcome(
            summary=f"Exit code {code} after {time.perf_counter() - began:.1f} s",
            data={"code": code, "output": output[-1500:]},
            told=f"exit code {code}\n{output or '(it printed nothing)'}",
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
