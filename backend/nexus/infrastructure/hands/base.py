"""What it takes to operate an application the way assistive technology does.

Windows describes its buttons and fields to screen readers. NEXUS reads the same description, so
it needs no video of the screen and no model to find a button.
"""

import re
import threading
from abc import ABC, abstractmethod
from collections.abc import Collection
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, ClassVar

from rapidfuzz import fuzz

from nexus.domain.language.text import fold

# Work on another window goes on in a thread, which nobody can end from outside. Whoever waits for it sets this one when
# the work is not wanted any more, and the thread looks at it between two letters.
UNWANTED: ContextVar[threading.Event | None] = ContextVar("unwanted", default=None)


class HandsError(Exception):
    """Why an application could not be operated, in words for the user."""


@dataclass(frozen=True, slots=True)
class Window:
    id: int
    title: str
    app: str


@dataclass(frozen=True, slots=True)
class Worked:
    """The window that a task was at work in, what the program is called, and the request in the words of the user."""

    window: Window
    program: str
    asked: str


@dataclass(frozen=True, slots=True)
class Control:
    id: int
    name: str
    role: str
    enabled: bool = True
    password: bool = False
    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0
    # What `look` adds. The text of a field or the choice of a list, and never that of a password.
    value: str = ""
    # `on`, `off` or `mixed` for a box, `chosen` for one of several, `closed` or `open` for what shows more of itself.
    state: str = ""
    # A page to write on, and no line of a form.
    long: bool = False
    # The name the program itself gives it, which is the same in every language.
    key: str = ""
    # What a list can be put to, where the program says so without opening it.
    choices: tuple[str, ...] = ()
    # It is a part of the window that has to be scrolled to. It can be pressed all the same.
    beyond: bool = False

    @property
    def label(self) -> str:
        """The name as it is read on the screen: “&Save\\tCtrl+S” of an older program is “Save”."""
        return " ".join(re.sub(r"&(?=\S)", "", self.name.partition("\t")[0]).split())

    @property
    def center(self) -> tuple[int, int]:
        return self.left + self.width // 2, self.top + self.height // 2


CLICKABLE = frozenset(
    {
        "button",
        "link",
        "menuitem",
        "tab",
        "checkbox",
        "radio",
        "listitem",
        "treeitem",
        "combobox",
        "splitbutton",
        "edit",
        "document",
    }
)
WRITABLE = frozenset({"edit", "document", "combobox"})


class Hands(ABC):
    # Whether the windows of other applications can be reached on this system at all.
    reach: ClassVar[bool] = True
    # How long a window takes to answer, next to a real one. A pretend one answers at once.
    pace: ClassVar[float] = 1.0
    # Where a task was last at work, for the request after it: “add milk to it”.
    worked_in: Worked | None = None

    @abstractmethod
    def windows(self) -> list[Window]:
        """Visible windows from front to back, without the ones of NEXUS."""

    @abstractmethod
    def controls(self, window: int) -> list[Control]: ...

    def picture(self, window: int) -> Any:
        """What this window shows, also where another one lies over it, as an array of rows of points in blue, green and
        red. `None` where that cannot be had."""
        return None

    def look(self, window: int) -> list[Control]:
        """The same with what the fields hold and how the boxes stand, and without the frame that every window has."""
        return self.controls(window)

    def active(self, window: int, others: Collection[int] = ()) -> Window:
        """The dialog that is open over this window, or one that the program has opened beside it, or else the window
        itself. `others` are windows of the same program that have nothing to do with it."""
        found = next((one for one in self.windows() if one.id == window), None)
        if found is None:
            raise HandsError("This window was closed.")
        return found

    @abstractmethod
    def show(self, window: int, state: str) -> None:
        """`focus`, `minimise` or `maximise`."""

    @abstractmethod
    def close(self, window: int) -> None: ...

    @abstractmethod
    def press(self, window: int, control: Control) -> None: ...

    @abstractmethod
    def write(self, window: int, text: str, control: Control | None) -> None:
        """Type at the place of the cursor, in this field if one is named."""

    @abstractmethod
    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None:
        """Type into this field, in place of what it holds or after it."""

    @abstractmethod
    def keys(self, window: int, combination: str) -> None: ...

    @abstractmethod
    def scroll(self, window: int, amount: int) -> None: ...

    @abstractmethod
    def pointer(self) -> tuple[int, int]:
        """Where the mouse is. If the user moves it, NEXUS lets go."""

    def interrupted(self) -> bool:
        """Whether to let go at once: the task was stopped, or the user holds Escape down."""
        unwanted = UNWANTED.get()
        return unwanted is not None and unwanted.is_set()

    def target(self, name: str = "") -> Window:
        """The window in front, or the first one whose title or application matches."""
        windows = self.windows()
        if not windows:
            raise HandsError("No application window is open.")
        if not name:
            return windows[0]
        wanted = fold(name)
        ranked = [
            (
                max(
                    fuzz.partial_ratio(wanted, fold(window.title)),
                    fuzz.ratio(wanted, fold(window.app)) + 5,
                ),
                -place,
                window,
            )
            for place, window in enumerate(windows)
        ]
        best = max(ranked, key=lambda row: row[:2])
        if best[0] < 80:
            raise HandsError(f"No open window matches “{name}”.")
        return best[2]


def find_control(controls: list[Control], name: str, roles: frozenset[str]) -> Control:
    """The control a person would mean by this name. Two equal candidates are an error, not a guess."""
    wanted = fold(name)
    ranked: list[tuple[float, Control]] = []
    for control in controls:
        if control.role not in roles or not control.enabled or control.width <= 0:
            continue
        label = fold(control.name)
        if not label:
            continue
        if label == wanted:
            points = 100.0
        elif label.startswith(wanted) or f" {wanted} " in f" {label} ":
            points = 94.0 - min(10, (len(label) - len(wanted)) / 8)
        else:
            points = fuzz.ratio(wanted, label) * 0.95
        if points >= 80:
            ranked.append((points, control))
    if not ranked:
        raise HandsError(f"I see nothing called “{name}” in this window.")
    ranked.sort(key=lambda row: -row[0])
    best = [control for points, control in ranked if ranked[0][0] - points < 1]
    distinct = {(control.left, control.top) for control in best}
    if len(distinct) > 1:
        raise HandsError(f"“{name}” appears {len(distinct)} times in this window. Say which one with more words.")
    return best[0]


class NoHands(Hands):
    """Systems NEXUS cannot operate yet."""

    reach = False

    def windows(self) -> list[Window]:
        raise HandsError("Operating other applications works on Windows only, for now.")

    def controls(self, window: int) -> list[Control]:
        return []

    def show(self, window: int, state: str) -> None: ...

    def close(self, window: int) -> None: ...

    def press(self, window: int, control: Control) -> None: ...

    def write(self, window: int, text: str, control: Control | None) -> None: ...

    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None: ...

    def keys(self, window: int, combination: str) -> None: ...

    def scroll(self, window: int, amount: int) -> None: ...

    def pointer(self) -> tuple[int, int]:
        return 0, 0
