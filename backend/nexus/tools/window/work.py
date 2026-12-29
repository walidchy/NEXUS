"""The window that one task is at work in: finding it, seeing what is in it, and what a change has done to it."""

import asyncio
import contextlib
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from nexus.domain.language.text import keys
from nexus.infrastructure.hands import Control, HandsError, Window, Worked
from nexus.security.places import Forbidden
from nexus.tools.apps import installed
from nexus.tools.base import Toolbox, ToolError
from nexus.tools.desktop import do
from nexus.tools.window import limits, view
from nexus.tools.window.beside import Beside
from nexus.tools.window.document import Document, shows

# So many changes in the windows of other programs belong to one task, and no more.
MOST = 20
# Seconds a program that was opened a moment ago is waited for, and a window that has been touched. The first dialog for a
# file takes its time: Windows loads half of the Explorer for it.
_COMES, ANSWERS, FIRST_DIALOG = 10.0, 5.0, 12.0

Act = Callable[[Window, list[Control]], None]
NOTHING_NEW = "Nothing in the window has changed"


@dataclass
class Work:
    """The window of the program, and what this task has seen of it and done in it."""

    home: Window
    # The other windows that the program had when the task came to it. The user may go on working in them.
    others: frozenset[int] = frozenset()
    # What is in front of it now: itself, or a dialog. Nothing, once it was closed.
    now: Window | None = None
    seen: list[Control] = field(default_factory=list)
    # What has a number, in the order of the numbers, and whether the model was given this list.
    listed: list[Control] = field(default_factory=list)
    told: bool = False
    done: int = 0
    pressed: set[str] = field(default_factory=set)
    # What this task has written into, so that it does not take its own text for that of somebody else.
    written: set[tuple[str, str]] = field(default_factory=set)
    # Where a file goes whose name was written into a dialog.
    file: Path | None = None
    # Whether the program has answered with what is missing or wrong, and nothing went through since then.
    refused: bool = False
    # What can come next, in NEXUS's own words. See `ahead.py`.
    next: str = ""

    @classmethod
    def begin(cls, name: str, box: Toolbox, beside: Beside | None = None) -> "Work":
        """Find the window of this program, or the one in front, and look at it once it has come to rest. Of several it is
        the one that `beside` knows to be meant.

        A program that is starting may show another window first, for a moment, and its own one empty.
        """
        until = time.monotonic() + _COMES * box.hands.pace
        while True:
            try:
                home = _find(name, box, until, beside)
                around = {window.id for window in box.hands.windows() if window.app == home.app}
                work = cls(home, frozenset(around - {home.id}))
                work._settle(box)
            except HandsError as error:
                if time.monotonic() >= until:
                    raise ToolError(str(error)) from error
                time.sleep(0.3)
            else:
                return work

    def _settle(self, box: Toolbox) -> None:
        """Look until there is something in the window and it looks the same twice, or for a moment at least."""
        self.look(box)
        last, until = None, time.monotonic() + ANSWERS * box.hands.pace
        while ((now := self._state()) != last or not self.listed) and time.monotonic() < until:
            last = now
            time.sleep(0.2)
            self.look(box)

    def look(self, box: Toolbox) -> None:
        """See what is in the window now, or in the dialog that has come up over it."""
        if reason := limits.of_window(self.home, limits.full(box)):
            raise Forbidden(reason)
        window = self._place(box)
        if reason := limits.of_window(window, limits.full(box)):
            raise Forbidden(reason)
        seen = view.in_front(box.hands.look(window.id))
        self.now, self.seen, self.listed = window, seen, view.in_numbers(seen)
        pages = [one for one in seen if one.long]
        if pages and window.id == self.home.id and not any(page.value.strip() for page in pages):
            # Its title is no longer the name of what was open before. Once something is written it may be the first line.
            self.home = window

    def _place(self, box: Toolbox) -> Window:
        """Where the task goes on: in what has come up over the window, or where it was, while that is still there."""
        window = box.hands.active(self.home.id, self.others)
        if window.id == self.home.id and self.now and self.now.id != self.home.id:
            # NEXUS itself is in front while it asks for a yes, and not the window that the program had opened beside.
            with contextlib.suppress(HandsError):
                return box.hands.active(self.now.id, self.others)
        return window

    def goes_on_from(self, before: "Work") -> None:
        """The same task has looked anew. What it did in this window still counts, and how much it did in all."""
        self.done = before.done
        if before.home.id == self.home.id:
            self.pressed, self.written = before.pressed, before.written

    def count(self) -> None:
        """One more change, if there may be one."""
        if self.done >= MOST:
            raise ToolError(
                f"NEXUS has done {MOST} things in other programs for this task, and does no more in one go."
            )
        self.done += 1

    async def act(self, box: Toolbox, act: Act, patience: float = ANSWERS) -> str:
        """Look, do it, look again until the window has come to rest, and say what is new in it.

        It is looked at right before as well: there may have been a question in between, and minutes until its answer.
        """

        def go() -> None:
            window = self._place(box)
            act(window, box.hands.look(window.id))

        before, was = self.now, self._state()
        await do(box, go)
        began, last = time.monotonic(), None
        while True:
            await asyncio.sleep(0.3 * box.hands.pace)
            try:
                await asyncio.to_thread(self.look, box)
            except HandsError:
                self.now, self.seen, self.listed = None, [], []
                return "The window is closed"
            now = self._state()
            # It is at rest when it looks the same twice. Nothing new at all may only mean that it is slow.
            if (now == last and now != was) or time.monotonic() - began > patience * box.hands.pace:
                break
            last = now
        if self.now and before and self.now.id != before.id:
            back = self.now.id == self.home.id
            return f"“{before.title}” is closed" if back else f"“{self.now.title}” has come up"
        return "The window has changed" if now != was else NOTHING_NEW

    def _state(self) -> tuple[Window | None, list[tuple[str, str, str, str, bool]]]:
        return self.now, [(one.role, one.name, one.value, one.state, one.enabled) for one in self.seen]


@dataclass
class Task:
    beside: Beside
    work: Work | None = None


# The steps of a task run one after the other in one task of asyncio. Each task gets its own when it begins, which is when
# its tools are offered.
TASK: ContextVar[Task | None] = ContextVar("task_in_a_window", default=None)


def at_work(box: Toolbox) -> Work:
    """What this task is at work in. A small model likes to write before it has read. When the request names the program,
    that is no guess: its window is looked at now."""
    task = TASK.get()
    if task and task.work:
        return task.work
    if task is None or not task.beside.program:
        raise ToolError(
            "Nothing was done, because no window was read yet. Call window_read first: it gives the numbers."
        )
    return enter(task, task.beside.program, box)


def enter(task: Task, name: str, box: Toolbox) -> Work:
    """Begin in the window of this program, and keep it in mind for the request after this one."""
    task.work = Work.begin(name, box, task.beside)
    home = task.work.home
    box.hands.worked_in = Worked(home, called(home, box), task.beside.said)
    return task.work


def asked() -> str:
    """The request, as the model on this computer was given it. A strong model needs no reminder."""
    task = TASK.get()
    return task.beside.asked if task else ""


def asked_about() -> str:
    """What the request calls the program that it is about, or nothing."""
    task = TASK.get()
    return task.beside.program if task else ""


def called(window: Window, box: Toolbox) -> str:
    """The name people know the program by, and not that of its file."""
    file = f"{window.app.casefold()}.exe"
    return next((app.name for app in box.applications if app.file == file), window.app[:1].upper() + window.app[1:])


def _find(name: str, box: Toolbox, until: float, beside: Beside | None = None) -> Window:
    """The window that is meant, or the one in front. A program that was opened a moment ago gets the time to show one, and
    Notepad the time to show the text that is meant: until then it goes on showing another."""
    if name and (reason := limits.of_window(Window(0, name, name), limits.full(box))):
        raise Forbidden(reason)
    files = {app.file.removesuffix(".exe") for app in installed(name, box) if app.file} if name else set()
    text, last = (beside.document, beside.window) if beside else (None, None)
    while True:
        windows = [window for window in box.hands.windows() if text is None or not _shows_another(window, text)]
        found = next((window for window in windows if window.app.casefold() in files), None) or _by_name(
            name, windows, box
        )
        if found and last and found.app == last.app:
            found = next((window for window in windows if window.id == last.id), found)
        if found:
            return found
        if time.monotonic() >= until:
            break
        time.sleep(0.3)
    if text:
        raise ToolError(
            f'{text.file.name} is not open in Notepad. Your next call: files_open(path: "{text.path}")', absent=True
        )
    if not name:
        raise ToolError("No window of another program is open.")
    is_open = ", ".join(dict.fromkeys(called(window, box) for window in windows)) or "nothing"
    raise ToolError(f"{name} has no window. Call app_open first, if it is a program. Open are: {is_open}.", absent=True)


def _shows_another(window: Window, text: Document) -> bool:
    return window.app.casefold() == "notepad" and not shows(window.title, text.file)


def _by_name(name: str, windows: list[Window], box: Toolbox) -> Window | None:
    """By what stands in its title, or by one word of what was said: “Paper options” is about Paper."""
    try:
        found = box.hands.target(name)
        # Of the windows of this program, some may show something else than what is meant.
        same = [window for window in windows if window.app == found.app]
        return next((window for window in same if window.id == found.id), next(iter(same), None))
    except HandsError:
        said = {word for word in keys(name) if len(word) > 3}
        return next((window for window in windows if said & {*keys(window.title), window.app.casefold()}), None)
