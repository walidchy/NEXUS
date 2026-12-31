"""A window as a model reads it: what it says, and a short list with numbers.

The model that comes along holds eight thousand tokens, and a dialog of Windows alone has fifty controls. So what cannot be
used is left out, what stands there twice is said once, and the rest is a line each.
"""

import re
from collections.abc import Iterable

from nexus.domain.language.text import brief
from nexus.infrastructure.hands import Control, Window
from nexus.infrastructure.hands.base import WRITABLE
from nexus.tools.base import ROOM

# How many controls get a number, and how many letters of a text are shown: beside a list, and when it was asked for.
LISTED, BESIDE, WHOLE = 30, 300, 2400
# The same for a model that has room for it. A page of a site has a hundred things to press, and a talk in a chat is
# longer than three lines.
_WIDE = (100, 2000, 8000)
# The field for the name in the dialog for a file that is saved, and in the one for a file that is opened, and the buttons
# of both that go on with it and that do not: as Windows calls them, and as a Mac does.
_SAVE_FIELD, _OPEN_FIELD = frozenset({"FileNameControlHost", "saveAsNameTextField"}), frozenset({"1148", "open-panel"})
FILE_FIELD, GO_ON = _SAVE_FIELD | _OPEN_FIELD, frozenset({"1", "OKButton"})
# A Mac asks for the name when something unsaved is closed, and has a button there that throws it away.
_OR_NOT = frozenset({"2", "CancelButton", "DontSaveButton"})
# The buttons of a question in a program of Windows 11, which stand next to each other.
_FIRST_ANSWER, _NEAR = "PrimaryButton", 6
_ANSWERS = frozenset({_FIRST_ANSWER, "SecondaryButton", "CloseButton"})
_WORDS = {
    "edit": "field",
    "combobox": "choice",
    "checkbox": "box",
    "radio": "option",
    "menuitem": "menu",
    "listitem": "entry",
    "treeitem": "entry",
    "splitbutton": "button",
}
# How a line of this list begins, whatever its program. Nobody writes a note like that.
_A_LINE = re.compile(
    rf"(?m)^\s*\d{{1,2}}\. (?:{'|'.join({*_WORDS.values(), 'page', 'switch', 'link', 'tab', 'document'})}) "
    r"(?:“|without a name)"
)
# What comes first when not everything gets a number: fields, then boxes, then buttons, then menus, then entries.
_WEIGHT = (WRITABLE, {"checkbox", "radio"}, {"button", "splitbutton", "tab"}, {"menuitem"})


def in_front(seen: list[Control]) -> list[Control]:
    """What can be used now. A program of Windows 11 asks its question inside its own window, over everything else that is
    there, and until it is answered nothing else of the window can be used."""
    if not asks(seen):
        return seen
    begins = next(at for at, one in enumerate(seen) if one.key == _FIRST_ANSWER)
    ends = max(at for at, one in enumerate(seen[: begins + _NEAR]) if one.key in _ANSWERS)
    return seen[: ends + 1]


def asks(seen: Iterable[Control]) -> bool:
    """Whether the program asks a question inside its window."""
    return any(one.key == _FIRST_ANSWER and one.role == "button" for one in seen)


def most() -> int:
    """How many controls get a number for the model that is at work."""
    return _WIDE[0] if ROOM.get() else LISTED


def letters(whole: bool = False) -> int:
    """How much of what a window says is shown: all that was asked for, or what stands beside a change."""
    wide, narrow = (_WIDE[2], WHOLE) if whole else (_WIDE[1], BESIDE)
    return wide if ROOM.get() else narrow


def in_numbers(seen: Iterable[Control]) -> list[Control]:
    """What can be used in a window: without what has no name, stands there twice, or is out of reach. What has to be
    scrolled to comes after what can be seen."""
    kept: list[Control] = []
    known = set()
    for control in seen:
        place = (control.role, control.label, control.left, control.top, control.key)
        if control.role == "text" or not control.enabled or place in known or not _is_there(control):
            continue
        if control.label or control.role in WRITABLE:
            known.add(place)
            kept.append(control)
    if for_a_file(kept):
        # The rest of this dialog shows folders, which nobody needs who writes the whole path.
        return [one for one in kept if one.key in FILE_FIELD | GO_ON | _OR_NOT or one.role == "combobox"]
    first = sorted(range(len(kept)), key=lambda at: (kept[at].beyond, _weight(kept[at]), at))[: most()]
    return [kept[at] for at in sorted(first, key=lambda at: (kept[at].beyond, at))]


def _is_there(control: Control) -> bool:
    return control.width > 0 or control.beyond


def _weight(control: Control) -> int:
    return next((place for place, roles in enumerate(_WEIGHT) if control.role in roles), len(_WEIGHT))


def for_a_file(controls: Iterable[Control]) -> bool:
    """Whether this is the dialog that asks for the name of a file."""
    return any(control.key in FILE_FIELD for control in controls)


def saves(controls: Iterable[Control]) -> bool:
    """Whether it asks where a file goes, and not which one to open."""
    return any(control.key in _SAVE_FIELD for control in controls)


def written(window: Window, called: str, seen: list[Control], listed: list[Control], letters: int = BESIDE) -> str:
    """What the window says, and then what can be used, each with its number."""
    names = {control.label for control in listed}
    said = [_said(control) for control in sorted(seen, key=lambda one: one.beyond) if control.role == "text"]
    text = " · ".join(dict.fromkeys(line for line in said if line and line not in names))
    lines = [f"Window “{brief(window.title, 80)}” of {called}"]
    if text:
        lines.append(f"It says: {brief(text, letters)}")
    lines += [_line(number, control, letters) for number, control in enumerate(listed, start=1)]
    usable = sum(1 for one in seen if one.role != "text" and one.enabled and one.name and _is_there(one))
    if len(listed) == most() < usable:
        lines.append(f"({usable - len(listed)} more are not listed)")
    return "\n".join(lines)


def _said(control: Control) -> str:
    """A text, or a field that can only be read, with what is in it."""
    name, value = control.label, " ".join(control.value.split())
    return f"{name}: {value}" if name and value and value != name else name or value


def _line(number: int, control: Control, letters: int) -> str:
    switches = control.role == "button" and control.state in {"on", "off"}
    word = "page" if control.long else "switch" if switches else _WORDS.get(control.role, control.role)
    said = f"{number}. {word} " + (f"“{brief(control.label, 60)}”" if control.label else "without a name")
    if control.role in WRITABLE:
        held = control.value.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not held:
            return f"{said}: empty"
        if control.long:
            return f"{said}:\n{_ends(held, letters)}"
        others = [choice for choice in control.choices if choice != control.value]
        return f"{said}: {brief(' '.join(held.split()), 120)}" + (
            f" (or {brief(', '.join(others), 160)})" if others else ""
        )
    marks = [control.state] if control.state in {"on", "off", "mixed", "chosen"} else []
    marks += ["further down"] if control.beyond else []
    return f"{said} ({', '.join(marks)})" if marks else said


def lists(text: str) -> bool:
    """Whether a text holds lines of such a list: “4. button “Close Tab””."""
    return _A_LINE.search(text) is not None


def _ends(text: str, letters: int) -> str:
    """A long text as its beginning and its end, which is where one goes on writing."""
    return text if len(text) <= letters else f"{text[: letters // 2].rstrip()}\n[…]\n{text[-letters // 2 :].lstrip()}"
