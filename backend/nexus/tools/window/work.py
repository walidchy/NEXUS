"""The window that one task is at work in: finding it, seeing what is in it, and what a change has done to it."""

import asyncio
import contextlib
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from nexus.domain.language.text import keys
from nexus.infrastructure.hands import Control, Drawn, HandsError, Window
from nexus.infrastructure.vision import Look, VisionError
from nexus.security.places import Forbidden
from nexus.tools.apps import installed, program_named
from nexus.tools.base import ROUND, Toolbox, ToolError
from nexus.tools.desktop import do
from nexus.tools.window import limits, view
from nexus.tools.window.beside import Beside

# So many changes in the windows of other programs belong to one task, and no more. With full access it is three times
# as many: looking for somebody on a site, opening the talk and writing there is ten of them already.
MOST, MOST_FREE = 20, 60
# Seconds a program that was opened a moment ago is waited for, and a window that has been touched. The first dialog for a
# file takes its time: Windows loads half of the Explorer for it.
_COMES, ANSWERS, FIRST_DIALOG = 10.0, 5.0, 12.0

# How long a window that is only seen is given to come to rest after a step, and the time between two pictures of it.
_RESTS, _BLINK = 2.5, 0.3
# Two pictures are the same when no more than so many of a thousand places differ: a cursor blinks, a clock goes on.
_FLICKER = 2

Act = Callable[[Window, list[Control]], None]
NOTHING_NEW = "Nothing in the window has changed"
NOTHING_SEEN = "Nothing in the picture has changed"


@dataclass(frozen=True, slots=True)
class Aim:
    """A place in the window that a model points at, and what is known of it before anything is done there."""

    at: tuple[int, int]
    to: tuple[int, int] | None = None
    # What the program says stands there, or else what is written there. Nothing, where neither is known.
    names: tuple[str, ...] = ()
    # A press there only puts the cursor into a field.
    is_a_field: bool = False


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
    # The user gave full access: any key of the keyboard may be pressed here, and not only the common ones.
    free: bool = False
    # The model was shown a picture of the window, and works by that: what comes of a step it is shown as well.
    look: Look | None = None
    # The place it points at, and what stands there.
    aim: Aim | None = None
    # Which picture it had before it when it wrote the answer that is being carried out, and which answer that is. The
    # pictures that come of the steps in one answer it only sees after the last of them.
    basis: tuple[int, Look | None] | None = None
    # In which answer something was done here last.
    changed_in: int | None = None

    @classmethod
    def begin(cls, name: str, box: Toolbox, at_rest: bool = True) -> "Work":
        """Find the window of this program, or the one in front, and look at it once it has come to rest.

        A program that is starting may show another window first, for a moment, and its own one empty. One that describes
        nothing of itself never comes to rest: for a picture of it, one look is enough.
        """
        until = time.monotonic() + _COMES * box.hands.pace
        if box.shell:
            box.shell.point_soon()
        while True:
            try:
                home = _find(name, box, until)
                around = {window.id for window in box.hands.windows() if window.app == home.app}
                work = cls(home, frozenset(around - {home.id}), free=limits.full(box))
                work._settle(box) if at_rest else work.glance(box)
            except HandsError as error:
                if time.monotonic() >= until:
                    raise ToolError(str(error)) from error
                time.sleep(0.3)
            else:
                return work

    def _settle(self, box: Toolbox) -> None:
        """Look until there is something in the window and it looks the same twice, or for a moment at least."""
        self.look_at(box)
        last, until = None, time.monotonic() + ANSWERS * box.hands.pace
        while ((now := self._state()) != last or not self.listed) and time.monotonic() < until:
            last = now
            time.sleep(0.2)
            self.look_at(box)

    def look_at(self, box: Toolbox) -> None:
        """See what is in the window now, or in the dialog that has come up over it."""
        if reason := limits.of_window(self.home, limits.full(box)):
            raise Forbidden(reason)
        window = self._place(box)
        if reason := limits.of_window(window, limits.full(box)):
            raise Forbidden(reason)
        seen = view.in_front(box.hands.look(window.id))
        self.now, self.seen, self.listed = window, seen, view.in_numbers(seen)

    def glance(self, box: Toolbox) -> None:
        """The same for a window that may say nothing of itself. That is why it is looked at in a picture."""
        try:
            self.look_at(box)
        except HandsError:
            self.now, self.seen, self.listed = self._place(box), [], []

    def pictured(self) -> Look | None:
        """The picture that the model points into."""
        if self.basis is None or self.basis[0] != ROUND.get():
            self.basis = ROUND.get(), self.look
        return self.basis[1]

    async def see(self, box: Toolbox) -> Look:
        """A picture of the window as it is now. What a field for a password or a card holds is black in it."""
        self.pictured()
        await asyncio.to_thread(self.glance, box)
        hidden = [one for one in self.seen if limits.of_field(one) and not one.beyond]
        try:
            self.look = await box.vision.look(box.hands, (self.now or self.home).id, hidden)
        except VisionError as error:
            raise ToolError(str(error)) from error
        return self.look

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
        most = MOST_FREE if self.free else MOST
        if self.done >= most:
            raise ToolError(
                f"NEXUS has done {most} things in other programs for this task, and does no more in one go."
            )
        self.done += 1

    async def act(self, box: Toolbox, act: Act, patience: float = ANSWERS) -> str:
        """Look, do it, look again until the window has come to rest, and say what is new in it.

        It is looked at right before as well: there may have been a question in between, and minutes until its answer.
        """

        def go() -> None:
            window = self._place(box)
            act(window, self._seen_in(window, box))

        self.changed_in = ROUND.get()
        if self.look:
            return await self._act_by_sight(box, go)
        before, was = self.now, self._state()
        await do(box, go)
        began, last = time.monotonic(), None
        while True:
            await asyncio.sleep(0.3 * box.hands.pace)
            try:
                await asyncio.to_thread(self.look_at, box)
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

    def _seen_in(self, window: Window, box: Toolbox) -> list[Control]:
        try:
            return box.hands.look(window.id)
        except HandsError:
            if self.look is None:
                raise
            return []

    async def _act_by_sight(self, box: Toolbox, go: Callable[[], None]) -> str:
        """Do it, and wait until the window looks the same twice. A video never does, and is not waited for."""
        self.pictured()
        was = await asyncio.to_thread(self.as_it_is, box)
        before = self.now
        await do(box, go)
        began, last = time.monotonic(), was
        while True:
            await asyncio.sleep(_BLINK * box.hands.pace)
            try:
                now = await asyncio.to_thread(self.as_it_is, box)
            except HandsError:
                self.now, self.seen, self.listed, self.look = None, [], [], None
                return "The window is closed"
            rests = last is not None and now is not None and alike(last, now)
            changed = was is None or now is None or not alike(was, now)
            if (rests and changed) or time.monotonic() - began > _RESTS * box.hands.pace:
                break
            last = now
        await asyncio.to_thread(self.glance, box)
        if self.now and before and self.now.id != before.id:
            return f"“{self.now.title}” is in front now"
        return "The window has changed" if changed else NOTHING_SEEN

    def as_it_is(self, box: Toolbox) -> Drawn | None:
        """The window where the task goes on, as it looks at this moment."""
        self.now = self._place(box)
        return box.hands.picture(self.now.id)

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
    task.work = Work.begin(task.beside.program, box)
    return task.work


def at_work_in() -> str:
    """The program whose window this task works in, by its file. Nothing, before it has looked at one."""
    task = TASK.get()
    return task.work.home.app.casefold() if task and task.work else ""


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
    return program_named(window.app, box)


def _find(name: str, box: Toolbox, until: float) -> Window:
    """The window that is meant, or the one in front. A program that was opened a moment ago gets the time to show one."""
    if name and (reason := limits.of_window(Window(0, name, name), limits.full(box))):
        raise Forbidden(reason)
    files = {app.file.removesuffix(".exe") for app in installed(name, box) if app.file} if name else set()
    while True:
        windows = box.hands.windows()
        found = next((window for window in windows if window.app.casefold() in files), None) or _by_name(
            name, windows, box
        )
        if found:
            return found
        if time.monotonic() >= until:
            break
        time.sleep(0.3)
    if not name:
        raise ToolError("No window of another program is open.")
    is_open = ", ".join(dict.fromkeys(called(window, box) for window in windows)) or "nothing"
    raise ToolError(f"{name} has no window. Call app_open first, if it is a program. Open are: {is_open}.", absent=True)


def _by_name(name: str, windows: list[Window], box: Toolbox) -> Window | None:
    """By what stands in its title, or by one word of what was said: “Paper options” is about Paper."""
    try:
        return box.hands.target(name)
    except HandsError:
        said = {word for word in keys(name) if len(word) > 3}
        return next((window for window in windows if said & {*keys(window.title), window.app.casefold()}), None)


def alike(one: Drawn, other: Drawn, every: int = 8) -> bool:
    """Whether two pictures show the same, by every eighth point of every eighth row, or by more of them."""
    import numpy as np

    first, second = one.points[::every, ::every].astype(np.int16), other.points[::every, ::every].astype(np.int16)
    if first.shape != second.shape or (one.left, one.top) != (other.left, other.top):
        return False
    differ = np.abs(first - second).max(axis=2) > 24
    return bool(differ.mean() * 1000 <= _FLICKER)
