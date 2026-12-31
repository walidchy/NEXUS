"""Closing a program: the way its own button does, or by force when the user says so. A website is closed in the browser."""

import asyncio
import contextlib
import time
from dataclasses import dataclass

import psutil

from nexus.application.say import say
from nexus.domain.language.known import PROGRAMS, Program, Site, program_of, site
from nexus.domain.language.names import SITE_NAMES, Named, Names, names_of
from nexus.domain.language.text import fold, keys
from nexus.domain.language.types import Kind, Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hands import HandsError, Window
from nexus.security.policy import Scope
from nexus.tools import tabs
from nexus.tools.apps import installed
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.pages import is_browser, site_of

# Ending these takes the session or the whole system down with them.
PROTECTED = frozenset(
    [
        "system",
        "registry",
        "smss",
        "csrss",
        "wininit",
        "winlogon",
        "services",
        "lsass",
        "svchost",
        "dwm",
        "explorer",
        "fontdrvhost",
        "sihost",
        "init",
        "systemd",
        "kthreadd",
        "launchd",
        "kernel_task",
        "windowserver",
        "loginwindow",
        "finder",
        "dock",
        "systemuiserver",
        "controlcenter",
        "coreaudiod",
        "gnome-shell",
        "xorg",
        "xwayland",
        "dbus-daemon",
        "nexus",
        "nexus-core",
        "msmpeng",
    ]
)
# How long a program is given to close its windows. One that asks about unsaved work is still there after it.
_PATIENCE = 4.0
# Windows draws the window of a Store application itself, and only its title says whose it is.
_FRAME = "applicationframehost"


@dataclass(frozen=True, slots=True)
class _Running:
    """What a name stands for: how to call the program, what its window may be called, and the files it runs as."""

    name: str
    titles: frozenset[str]
    files: tuple[str, ...]
    said: str = ""
    # On a Mac a program is a folder, and whatever runs from inside of it belongs to it.
    folder: str = ""


class CloseParams(Params):
    app: str
    force: bool = False


class AppClose(Tool[CloseParams]):
    """Nothing is lost this way: a program that holds unsaved work asks about it by itself."""

    name = "app.close"
    instant = True
    risk = Risk.LOW
    summary = (
        "Close a program that is running, like chrome or word, the way its own button does, or a website that is open, like "
        "youtube. A program may ask the user to save first. `force` ends it at once and loses unsaved work: only when the "
        "user says so."
    )
    params = CloseParams
    limit = 20.0
    offered = True

    def risk_of(self, params: CloseParams) -> Risk:
        return Risk.DESTRUCTIVE if params.force else Risk.LOW

    def title(self, params: CloseParams, box: Toolbox, language: Language) -> str:
        return say("app.end" if params.force else self.name, language, name=_running(params.app, box).name)

    def scope(self, params: CloseParams, box: Toolbox) -> Scope:
        program = _running(params.app, box)
        needed = any(file in PROTECTED for file in program.files)
        return Scope(
            key=f"{'end' if params.force else 'close'}:{program.files[0]}",
            label=f"Every {program.name} process of yours" if params.force else program.name,
            forbidden="The system needs this program" if needed and params.force else None,
        )

    async def run(self, params: CloseParams, box: Toolbox) -> Outcome:
        program = _running(params.app, box)
        return await (self._end(program, box) if params.force else self._close(program, box))

    async def verify(self, params: CloseParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        name = _running(params.app, box).name
        if not params.force:
            open_still = outcome.data["open_still"]
            return [Evidence(ok=True, label="It may be asking about unsaved work" if open_still else "It is closed")]
        await asyncio.sleep(0.3)
        left = sum(1 for pid in outcome.data["pids"] if _living(pid))
        return [Evidence(ok=not left, label=f"{left} processes are still there" if left else f"{name} has ended")]

    # -- the way its own button does ----------------------------------------------------------

    async def _close(self, program: _Running, box: Toolbox) -> Outcome:
        try:
            windows = await asyncio.to_thread(_windows_of, program, box)
            for window in windows:
                await asyncio.to_thread(box.hands.close, window.id)
            open_still = await self._left(windows, box)
        except HandsError as error:
            raise ToolError(str(error)) from error
        if not windows and (where := _site(program.said)):
            return await self._close_page(where, box)
        if not windows:
            if await asyncio.to_thread(_processes_of, program, box):
                raise ToolError(
                    f"{program.name} has no window to close. It goes on in the background until somebody ends it by force."
                )
            raise ToolError(f"{program.name} is not open.")
        if open_still:
            return Outcome(
                summary=f"{program.name} is still open",
                facts=[Fact(key="fact.still_open", values={"name": program.name})],
                data={"open_still": True},
                told=f"{program.name} was asked to close and is still open. It may be asking the user whether to save.",
            )
        return Outcome(
            summary=f"Closed {program.name}",
            facts=[Fact(key="fact.closed", values={"name": program.name})],
            data={"open_still": False},
        )

    async def _close_page(self, where: Site, box: Toolbox) -> Outcome:
        """Every tab that shows this site. “YouTube is closed” is not true while another page of it is there."""
        try:
            found = [tab for tab in await asyncio.to_thread(tabs.every, box) if site_of(tab.name) == where]
            if not found and (window := await asyncio.to_thread(_page_of, where, box)):
                found = [tabs.Tab(window, window.title, 1)]  # a browser that does not tell of its tabs
            if not found:
                raise ToolError(f"{where.name} is not open.")
            # From the last to the first, so that the numbers of the others stay what they are.
            gone = [await tabs.closed(tab, box) for tab in sorted(found, key=lambda tab: -tab.number)]
        except HandsError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"Closed {where.name}" if all(gone) else f"{where.name} is still open",
            facts=[Fact(key="fact.closed" if all(gone) else "fact.still_open", values={"name": where.name})],
            data={"open_still": not all(gone)},
        )

    @staticmethod
    async def _left(asked: list[Window], box: Toolbox) -> bool:
        """Whether a window is still there once the program has had its time."""
        ids, until = {window.id for window in asked}, time.monotonic() + _PATIENCE
        while ids and any(window.id in ids for window in await asyncio.to_thread(box.hands.windows)):
            if time.monotonic() > until:
                return True
            await asyncio.sleep(0.2)
        return False

    # -- by force -----------------------------------------------------------------------------

    @staticmethod
    async def _end(program: _Running, box: Toolbox) -> Outcome:
        found = await asyncio.to_thread(_processes_of, program, box)
        if not found:
            raise ToolError(f"{program.name} is not running.")
        refused = 0
        for process in found:
            try:
                process.terminate()
            except psutil.AccessDenied:
                refused += 1
            except psutil.NoSuchProcess:
                continue
        if refused == len(found):
            raise ToolError(f"The system does not let you close {program.name}.")
        _, left = await asyncio.to_thread(psutil.wait_procs, found, 8)
        for process in left:
            with contextlib.suppress(psutil.Error):
                process.kill()
        return Outcome(
            summary=f"Ended {program.name}",
            facts=[Fact(key="fact.stopped", values={"name": program.name})],
            data={"pids": [process.pid for process in found]},
        )


def _running(said: str, box: Toolbox) -> _Running:
    """The program people mean by a name: “Word” is Microsoft Word here, and runs as `winword.exe`."""
    here = installed(said, box)
    app = here[0] if len(here) == 1 else None
    known = (program_of(app.file, app.package, app.name) if app else None) or _known(said)
    # Many entries of the Start menu are a console with a script. Its file is every other console, too.
    own = app.file if app and not (known and known.role == "shell") else ""
    names = {said, *((app.name,) if app else ()), *((known.name, *known.also) if known else ())}
    files = dict.fromkeys(_stem(file) for file in (*(known.files if known else ()), own, said) if file)
    where = None if app or known else _site(said)
    name = app.name if app else known.name if known else where.name if where else said
    folder = app.path if app and app.path.endswith(".app") else ""
    return _Running(name, frozenset(fold(called) for called in names), tuple(files), said, folder)


def _site(said: str) -> Site | None:
    found = names_of(SITE_NAMES).matches(list(keys(said)))
    return site(found[0].named.id) if found and found[0].score >= 90 else None


def _page_of(where: Site, box: Toolbox) -> Window | None:
    return next((one for one in box.hands.windows() if is_browser(one) and site_of(one.title) == where), None)


def _known(said: str) -> Program | None:
    found = Names(Named.of(Kind.APP, one.id, one.name, one.also) for one in PROGRAMS).matches(list(keys(said)))
    sure = found[0].named.id if found and found[0].score >= 90 else None
    return next((program for program in PROGRAMS if program.id == sure), None)


def _stem(file: str) -> str:
    return file.casefold().removesuffix(".exe").replace(" ", "")


def _windows_of(program: _Running, box: Toolbox) -> list[Window]:
    return [
        window
        for window in box.hands.windows()
        if _stem(window.app) in program.files or (_stem(window.app) == _FRAME and fold(window.title) in program.titles)
    ]


def _processes_of(program: _Running, box: Toolbox) -> list[psutil.Process]:
    machine = box.monitor.machine
    inside = machine.inside(program.folder) if program.folder else []
    found = {
        process.pid: process for process in (*inside, *(one for file in program.files for one in machine.find(file)))
    }
    return [process for process in found.values() if _stem(_name(process)) not in PROTECTED]


def _name(process: psutil.Process) -> str:
    try:
        return str(process.name())
    except psutil.Error:
        return ""


def _living(pid: int) -> bool:
    try:
        return bool(psutil.Process(pid).status() != psutil.STATUS_ZOMBIE)
    except psutil.Error:
        return False
