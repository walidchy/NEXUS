"""The three tools: read a window, write into a field of it, and press something in it.

Others wrote what a window says, so a task that has read one shows every change before it is made. After each change the
window is read again, and what is reported is what it says then.
"""

import asyncio
import re
import time
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, ClassVar

from pydantic import BeforeValidator

from nexus.application.say import say
from nexus.domain.language.control import SHORTCUTS
from nexus.domain.language.text import brief, fold, keys
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hands.base import CLICKABLE, WRITABLE, find_control
from nexus.providers.local import BESIDE
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret, redact
from nexus.tools.apps import installed
from nexus.tools.base import Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.desktop import FINAL, do, mark
from nexus.tools.window import limits, view
from nexus.tools.window.beside import Beside

# So many changes in the windows of other programs belong to one task, and no more.
MOST = 20
# Seconds a program that was opened a moment ago is waited for, and a window that has been touched.
_COMES, _ANSWERS = 10.0, 3.0
# These show more of a window, or less, and change nothing in it. These press what the window has chosen by itself.
_HARMLESS = frozenset({"esc", "tab", "shift+tab", "pageup", "pagedown"})
_CONFIRMS = frozenset({"enter", "space", "ctrl+enter"})
_ALSO_SAID = {
    "return": "enter",
    "escape": "esc",
    "control": "ctrl",
    "del": "delete",
    "page up": "pageup",
    "page down": "pagedown",
}
_FOLDERS = {
    "desktop": "Desktop",
    "bureau": "Desktop",
    "downloads": "Downloads",
    "telechargements": "Downloads",
    "pictures": "Pictures",
    "images": "Pictures",
}
# A small model sends the number as a number, and sometimes the whole line of the list.
Named = Annotated[str, BeforeValidator(lambda said: str(said) if isinstance(said, int) else said)]


@dataclass
class _Work:
    """The window one task is at work in, and how much it has done."""

    # The window of the program, and what is in front of it now: itself, or a dialog. Nothing, once it was closed.
    home: Window
    now: Window | None = None
    seen: list[Control] = field(default_factory=list)
    # What has a number, in the order of the numbers, and whether the model was given this list.
    listed: list[Control] = field(default_factory=list)
    told: bool = False
    done: int = 0
    pressed: set[str] = field(default_factory=set)
    # Where a file goes whose name was written into a dialog.
    file: Path | None = None
    # What can come next. See `_Next`.
    next: str = ""


@dataclass
class _Task:
    beside: Beside
    work: _Work | None = None


# The steps of a task run one after the other in one task of asyncio. Each gets its own when it begins: see `available`.
_TASK: ContextVar[_Task | None] = ContextVar("task_in_a_window", default=None)


def _work(box: Toolbox) -> _Work:
    """What this task is at work in. A small model likes to write before it has read. When the request names the program,
    that is no guess: its window is looked at now."""
    task = _TASK.get()
    if task and task.work:
        return task.work
    if task is None or not task.beside.program:
        raise ToolError(
            "Nothing was done, because no window was read yet. Call window_read first: it gives the numbers."
        )
    task.work = _begin(task.beside.program, box)
    return task.work


def _begin(name: str, box: Toolbox) -> _Work:
    try:
        window = _find(name, box)
        if reason := limits.of_window(window):
            raise Forbidden(reason)
        work = _Work(window)
        _look(work, box)
    except HandsError as error:
        raise ToolError(str(error)) from error
    return work


def _asked() -> str:
    """The request, as the model on this computer was given it. A strong model needs no reminder."""
    task = _TASK.get()
    return task.beside.asked if task else ""


def _folder(box: Toolbox) -> Path:
    """Where a new file belongs that was named without a folder: where the request says, or else in Documents."""
    said, home = keys(_asked()), box.places.home
    return next((home / folder for word, folder in _FOLDERS.items() if word in said), home / "Documents")


def _look(work: _Work, box: Toolbox) -> None:
    """See what is in the window now, or in the dialog that has come up over it."""
    window = box.hands.active(work.home.id)
    if reason := limits.of_window(window):
        raise Forbidden(reason)
    seen = box.hands.look(window.id)
    work.now, work.seen, work.listed = window, seen, view.in_numbers(seen)


def _called(window: Window, box: Toolbox) -> str:
    """The name people know the program by, and not that of its file."""
    file = f"{window.app.casefold()}.exe"
    return next((app.name for app in box.applications if app.file == file), window.app[:1].upper() + window.app[1:])


class _Next:
    """What a model is told after a step, in NEXUS's own words: how to go on in the window as it stands now."""

    def __get__(self, tool: object, owner: type) -> str:
        task = _TASK.get()
        return task.work.next if task and task.work else ""


class _WindowTool[P: Params](Tool[P]):
    risk = Risk.SENSITIVE
    offered = True
    instant = True
    # What a document says is the user's own, and what a page or a message says is not. A window does not say which it is.
    brings = frozenset({"outside", "private"})
    limit: ClassVar[float] = 45.0
    then = _Next()

    def available(self, box: Toolbox) -> bool:
        """Asked when a task begins. Beside these tools, a small model is also told when a request is one for them."""
        offered = box.settings.current.desktop_control and box.hands.reach
        task = _Task(Beside(box))
        _TASK.set(task)
        BESIDE.set(task.beside if offered else None)
        return offered

    @staticmethod
    def _off(box: Toolbox) -> str | None:
        on = box.settings.current.desktop_control
        return None if on else "Operating other applications is off. Turn it on in Settings"

    @staticmethod
    def _told(work: _Work, box: Toolbox, letters: int = view.BESIDE) -> str:
        if work.now is None:
            return "The window is closed."
        work.told = True
        return str(redact(view.written(work.now, _called(work.now, box), work.seen, work.listed, letters)))


class ReadParams(Params):
    app: str = ""


class WindowRead(_WindowTool[ReadParams]):
    name = "window.read"
    risk = Risk.READ_ONLY
    summary = (
        "Read the window of a program that is open: what it says, and its fields, buttons and menus, each with a number. "
        "For a request about something in a program, like writing in Notepad, filling in a form or changing an option. "
        "`app` is the name of the program."
    )
    params = ReadParams

    def title(self, params: ReadParams, box: Toolbox, language: Language) -> str:
        return say("desktop.read", language, app=params.app or say("window.front", language))

    def scope(self, params: ReadParams, box: Toolbox) -> Scope:
        name = params.app.strip()
        forbidden = self._off(box) or limits.of_window(Window(0, name, name))
        return Scope(key=f"window:{fold(name)}", label=name or "The window in front", forbidden=forbidden)

    async def run(self, params: ReadParams, box: Toolbox) -> Outcome:
        task = _TASK.get() or _Task(Beside(box))
        done = task.work.done if task.work else 0
        work = task.work = await asyncio.to_thread(_begin, params.app.strip(), box)
        work.done = done
        _TASK.set(task)
        work.next = view.after_a_look(work.listed, box.places.home, _asked())
        return Outcome(
            summary=f"Read the window of {_called(work.home, box)}",
            data={"window": work.home.title, "listed": len(work.listed)},
            told=self._told(work, box, view.WHOLE),
        )


def _find(name: str, box: Toolbox) -> Window:
    """The window that is meant, or the one in front. A program that was opened a moment ago gets the time to show one."""
    files = {app.file.removesuffix(".exe") for app in installed(name, box) if app.file} if name else set()
    until = time.monotonic() + _COMES * box.hands.pace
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
    is_open = ", ".join(dict.fromkeys(_called(window, box) for window in windows)) or "nothing"
    raise ToolError(f"{name} has no window. Call app_open first, if it is a program. Open are: {is_open}.", absent=True)


def _by_name(name: str, windows: list[Window], box: Toolbox) -> Window | None:
    """By what stands in its title, or by one word of what was said: “Paper options” is about Paper."""
    try:
        return box.hands.target(name)
    except HandsError:
        said = {word for word in keys(name) if len(word) > 3}
        return next((window for window in windows if said & {*keys(window.title), window.app.casefold()}), None)


class _Change[P: Params](_WindowTool[P]):
    """One change in the window that was read last."""

    @staticmethod
    def _never(work: _Work) -> str | None:
        """Why nothing is changed in this window as it stands, whatever it would be."""
        return limits.of_window(work.now or work.home) or limits.of_page(work.seen)

    def _scope(self, work: _Work, what: str, forbidden: str | None, box: Toolbox) -> Scope:
        window = work.now or work.home
        return Scope(
            key=f"window:{window.app.casefold()}:{what}",
            label=f"{_called(window, box)} · {window.title} · {what}"[:160],
            forbidden=self._off(box) or forbidden,
        )

    async def _do(self, work: _Work, box: Toolbox, act: Callable[[Window, list[Control]], None]) -> str:
        """Look, do it, look again until the window has come to rest, and say what is new in it.

        It is looked at right before as well: there may have been a question in between, and minutes until its answer.
        """
        if work.done >= MOST:
            raise ToolError(
                f"NEXUS has done {MOST} things in other programs for this task, and does no more in one go."
            )
        work.done += 1

        def go() -> None:
            window = box.hands.active(work.home.id)
            act(window, box.hands.look(window.id))

        before, was = work.now, _state(work.seen)
        await do(box, go)
        began, last = time.monotonic(), None
        while True:
            await asyncio.sleep(0.3 * box.hands.pace)
            try:
                await asyncio.to_thread(_look, work, box)
            except HandsError:
                work.now, work.seen, work.listed = None, [], []
                return "The window is closed"
            now = (work.now, _state(work.seen))
            changed = now != (before, was)
            # It is at rest when it looks the same twice. Nothing new at all may only mean that it is slow.
            if (now == last and changed) or time.monotonic() - began > _ANSWERS * box.hands.pace:
                break
            last = now
        if work.now and before and work.now.id != before.id:
            back = work.now.id == work.home.id
            return f"“{before.title}” is closed" if back else f"“{work.now.title}” has come up"
        return "The window has changed" if changed else "Nothing in the window has changed"


def _state(seen: list[Control]) -> list[tuple[str, str, str, str, bool]]:
    return [(one.role, one.name, one.value, one.state, one.enabled) for one in seen]


def _again(control: Control, seen: Iterable[Control]) -> Control:
    """The same control in the window as it is now."""
    same = [one for one in seen if (one.role, one.name, one.key) == (control.role, control.name, control.key)]
    if not same:
        raise HandsError(f"“{control.label}” is not there any more. Read the window again.")
    return min(same, key=lambda one: abs(one.left - control.left) + abs(one.top - control.top))


def _numbered(said: str, work: _Work, roles: frozenset[str]) -> Control:
    """The control with this number, or with this name: “3”, “3. button Save”, “Save”."""
    said = said.strip()
    number = re.match(r"\[?#?(\d{1,3})\b[.):\]]?", said)
    if not work.told and (number or roles is WRITABLE):
        # The model has not seen the list. Where there is one place to write, that is the one it means.
        fields = [control for control in work.listed if control.role in WRITABLE]
        if roles is WRITABLE and len(fields) == 1:
            return fields[0]
        raise ToolError("Nothing was done, because this window was not read yet. Call window_read first.")
    if number:
        if 1 <= int(number[1]) <= len(work.listed):
            return work.listed[int(number[1]) - 1]
        raise ToolError(f"There is no {number[1]} in the last list. Call window_read again.", absent=True)
    try:
        return find_control(work.listed, said, roles)
    except HandsError as error:
        raise ToolError(f"{error} Give a number of the list.", absent=True) from error


class WriteParams(Params):
    field: Named
    text: str


class WindowWrite(_Change[WriteParams]):
    name = "window.write"
    summary = (
        "Write text into a field or a page of the window you have read. `field` is its number in the list. `text` is all that "
        "belongs there, written out: a list with its items, a letter with its lines. In a field it takes the place of what is "
        "there, on a page it is added at the end."
    )
    params = WriteParams

    def _field(self, params: WriteParams, box: Toolbox) -> Control:
        control = _numbered(params.field, _work(box), WRITABLE)
        if control.role not in WRITABLE:
            raise ToolError(f"“{control.label}” is no field to write in. Press it with window_press.", absent=True)
        return control

    @staticmethod
    def _text(params: WriteParams, control: Control, box: Toolbox) -> str:
        """What is typed. The field for a file takes a place on this computer: “Desktop/list.txt” is one, with its folder."""
        text = params.text.replace("\r\n", "\n")
        if control.key not in view.FILE_FIELD:
            if not control.long:
                return " ".join(text.split())  # Enter in a line of a form would press its button
            if _is_only_named(text, _asked()):
                raise ToolError(
                    f"Nothing was written: “{brief(text, 60)}” is only its name. What stands in it is left to you, so think of "
                    "usual things, and do not ask. Your next call: window_write with all of its lines in one text.",
                    absent=True,
                )
            return text
        text = text.strip().strip("\"'") or "name.txt"
        # A name alone would go into whatever folder the dialog happens to show, and nobody could say where it is.
        whole = text if re.search(r"[\\/]", text) else str(_folder(box) / text)
        return str(box.places.locate(whole, change=True))

    def title(self, params: WriteParams, box: Toolbox, language: Language) -> str:
        control, text = self._field(params, box), params.text
        if control.key in view.FILE_FIELD:
            text = self._text(params, control, box)
        where = control.label or say("window.field", language)
        return say(self.name, language, text=brief(text, 60), field=where, app=_called(_work(box).home, box))

    def scope(self, params: WriteParams, box: Toolbox) -> Scope:
        work, control = _work(box), self._field(params, box)
        forbidden = self._never(work)
        try:
            self._text(params, control, box)
        except Forbidden as error:
            forbidden = forbidden or str(error)
        return self._scope(work, control.label, forbidden, box)

    async def run(self, params: WriteParams, box: Toolbox) -> Outcome:
        work, control = _work(box), self._field(params, box)
        text = self._text(params, control, box)
        if not text.strip():
            raise ToolError("There is nothing to write.")
        if holds_secret(text):
            raise ToolError("This looks like a password or a key. The user types it.")
        mark(box, control)

        def write(window: Window, seen: list[Control]) -> None:
            if reason := limits.of_page(seen):
                raise HandsError(reason)
            fresh = _again(control, seen)
            if fresh.long:
                box.hands.write(window.id, _what_is_new(text, fresh.value), fresh)
            else:
                box.hands.fill(window.id, text, fresh)

        await self._do(work, box, write)
        work.file = Path(text) if control.key in view.FILE_FIELD else work.file
        work.next = view.after_writing(work.listed, box.places.home, _asked(), work.file)
        return Outcome(
            summary=f"Wrote into “{control.label}”",
            data={"window": work.home.title, "field": control.name},
            told=f"Written into “{control.label}”.\n{self._told(work, box)}",
        )

    async def verify(self, params: WriteParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        """The field itself says whether the text is in it. One that says nothing has proved nothing."""
        work = _work(box)
        wanted = _squeezed(str(work.file) if view.for_a_file(work.listed) and work.file else params.text)
        there = any(
            wanted in _squeezed(one.value)
            for one in work.seen
            if one.role in WRITABLE and one.name == outcome.data["field"]
        )
        return [Evidence(ok=there, label="The text is in the field" if there else "The field does not show the text")]


class PressParams(Params):
    what: Named


class WindowPress(_Change[PressParams]):
    name = "window.press"
    summary = (
        "Press something in the window you have read: a button, a menu, an entry, or a box to turn it on or off. `what` is "
        "its number in the list, or a key: enter, esc, ctrl+s to save, ctrl+z to undo."
    )
    params = PressParams

    def _meant(self, params: PressParams, work: _Work) -> Control | str:
        said = params.what.strip().casefold()
        for word, key in _ALSO_SAID.items():
            said = said.replace(word, key)
        shortcut = re.sub(r"\s*[+-]\s*", "+", said)
        return shortcut if shortcut in SHORTCUTS else _numbered(params.what, work, CLICKABLE)

    def title(self, params: PressParams, box: Toolbox, language: Language) -> str:
        work = _work(box)
        meant, app = self._meant(params, work), _called(work.home, box)
        if isinstance(meant, str):
            return say("desktop.press", language, keys=meant.replace("+", " + ").title(), app=app)
        return say("desktop.click", language, name=meant.label, app=app)

    def risk_of(self, params: PressParams) -> Risk:
        task = _TASK.get()
        if task is None or task.work is None:
            return self.risk
        try:
            meant = self._meant(params, task.work)
        except ToolError:
            return self.risk
        if isinstance(meant, str):
            return Risk.LOW if meant in _HARMLESS else self.risk
        if FINAL.search(fold(meant.label)):
            return Risk.DESTRUCTIVE
        # A menu that opens and a page of an option window only show more of it.
        return Risk.LOW if meant.state in {"closed", "open"} or meant.role == "tab" else self.risk

    def scope(self, params: PressParams, box: Toolbox) -> Scope:
        work = _work(box)
        meant = self._meant(params, work)
        if isinstance(meant, Control):
            return self._scope(work, meant.label, self._never(work) or limits.of_control(meant.label), box)
        forbidden = None if meant == "esc" else self._never(work)
        if meant in _CONFIRMS and not forbidden:
            # It is not known which button these press, so they press none where one is out of the question.
            buttons = [one.label for one in work.seen if one.role in {"button", "splitbutton", "link"}]
            forbidden = next(filter(None, map(limits.of_control, buttons)), None)
        return self._scope(work, meant, forbidden, box)

    async def run(self, params: PressParams, box: Toolbox) -> Outcome:
        work = _work(box)
        meant = self._meant(params, work)
        name = meant if isinstance(meant, str) else meant.label
        if isinstance(meant, Control):
            mark(box, meant)

        def press(window: Window, seen: list[Control]) -> None:
            if meant != "esc" and (reason := limits.of_page(seen)):
                raise HandsError(reason)
            if isinstance(meant, str):
                box.hands.keys(window.id, meant)
            else:
                box.hands.press(window.id, _again(meant, seen))

        saves = work.file if view.for_a_file(work.seen) else None
        news = await self._do(work, box, press)
        if isinstance(meant, Control):
            now = next((one for one in work.seen if (one.key, one.name) == (meant.key, meant.name)), None)
            if now and now.state and now.state != meant.state:
                news = f"“{name}” is {now.state} now"
        if saves and not view.for_a_file(work.seen):
            work.file = None
            if await asyncio.to_thread(_comes, saves, _ANSWERS * box.hands.pace):
                news = f"{news}, and {saves} is there"
        work.pressed.add(name)
        work.next = view.after_a_press(work.listed, box.places.home, _asked(), frozenset(work.pressed))
        return Outcome(
            summary=f"Pressed “{name}”",
            data={"window": work.home.title, "pressed": name, "news": news},
            told=f"Pressed “{name}”.\n{self._told(work, box)}",
        )

    async def verify(self, params: PressParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        """What was new in the window when it was read again."""
        return [Evidence(ok=True, label=outcome.data["news"])]


def _comes(file: Path, seconds: float) -> bool:
    """Whether a file that a dialog has saved is in its place, now or soon."""
    until = time.monotonic() + seconds
    while not file.is_file():
        if time.monotonic() >= until:
            return False
        time.sleep(0.1)
    return True


def _is_only_named(text: str, asked: str) -> bool:
    """“Write a shopping list”, and the page would say “Shopping list”: a small model writes the name and not the thing."""
    name = re.escape(" ".join(fold(text).split()))
    return (
        bool(name) and re.search(rf"\b(a|an|some|my|the|un|une|des|la|le|ma|mon) {name}(?!\w)", fold(asked)) is not None
    )


def _what_is_new(text: str, held: str) -> str:
    """What is typed at the end of a page. A small model often sends all of the page, with its own line at the end."""
    held = held.replace("\r\n", "\n").replace("\r", "\n")
    old = _squeezed(held)
    if not old:
        return text
    if _squeezed(text).startswith(old):
        left, place = len(old), 0
        while left:
            left -= len(_squeezed(text[place]))
            place += 1
        text = text[place:]
        return text.lstrip("\n") if held.endswith("\n") else text
    return text if held.endswith("\n") else f"\n{text}"


def _squeezed(text: str) -> str:
    """The letters alone: a program may put spaces into a telephone number, and marks nobody sees into a name."""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e\u2066-\u2069\u00a0]+", "", text)


TOOLS: tuple[Tool[Any], ...] = (WindowRead(), WindowWrite(), WindowPress())
