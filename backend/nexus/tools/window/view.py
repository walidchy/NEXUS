"""A window as a model reads it: what it says, and a short list with numbers.

The model that comes along holds eight thousand tokens, and a dialog of Windows alone has fifty controls. So what cannot be
used is left out, what stands there twice is said once, and the rest is a line each.
"""

from collections.abc import Iterable

from nexus.domain.language.text import brief
from nexus.infrastructure.hands import Control, Window
from nexus.infrastructure.hands.base import WRITABLE

# How many controls get a number, and how many letters of a text are shown: beside a list, and when it was asked for.
LISTED, BESIDE, WHOLE = 30, 300, 2400
# The field of the dialog of Windows for a file that is saved, and of the one for a file that is opened, and the button of
# both that goes on with it.
_SAVE_FIELD, _OPEN_FIELD, GO_ON, _CANCEL = "FileNameControlHost", "1148", "1", "2"
FILE_FIELD = frozenset({_SAVE_FIELD, _OPEN_FIELD})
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
# What comes first when not everything gets a number: fields, then boxes, then buttons, then menus, then entries.
_WEIGHT = (WRITABLE, {"checkbox", "radio"}, {"button", "splitbutton", "tab"}, {"menuitem"})


def in_numbers(seen: Iterable[Control]) -> list[Control]:
    """What can be used in a window: without what has no name, stands there twice, or is out of reach."""
    kept: list[Control] = []
    known = set()
    for control in seen:
        place = (control.role, control.label, control.left, control.top)
        if control.role == "text" or not control.enabled or control.width <= 0 or place in known:
            continue
        if control.label or control.role in WRITABLE:
            known.add(place)
            kept.append(control)
    if for_a_file(kept):
        # The rest of this dialog shows folders, which nobody needs who writes the whole path.
        return [one for one in kept if one.key in {*FILE_FIELD, GO_ON, _CANCEL} or one.role == "combobox"]
    first = sorted(range(len(kept)), key=lambda at: (_weight(kept[at]), at))[:LISTED]
    return [kept[at] for at in sorted(first)]


def _weight(control: Control) -> int:
    return next((place for place, roles in enumerate(_WEIGHT) if control.role in roles), len(_WEIGHT))


def for_a_file(controls: Iterable[Control]) -> bool:
    """Whether this is the dialog that asks for the name of a file."""
    return any(control.key in FILE_FIELD for control in controls)


def saves(controls: Iterable[Control]) -> bool:
    """Whether it asks where a file goes, and not which one to open."""
    return any(control.key == _SAVE_FIELD for control in controls)


def written(window: Window, called: str, seen: list[Control], listed: list[Control], letters: int = BESIDE) -> str:
    """What the window says, and then what can be used, each with its number."""
    names = {control.label for control in listed}
    said = [_said(control) for control in seen if control.role == "text"]
    text = " · ".join(dict.fromkeys(line for line in said if line and line not in names))
    lines = [f"Window “{brief(window.title, 80)}” of {called}"]
    if text:
        lines.append(f"It says: {brief(text, letters)}")
    lines += [_line(number, control, letters) for number, control in enumerate(listed, start=1)]
    usable = sum(1 for one in seen if one.role != "text" and one.enabled and one.name and one.width > 0)
    if len(listed) == LISTED < usable:
        lines.append(f"({usable - LISTED} more are not listed)")
    return "\n".join(lines)


def _said(control: Control) -> str:
    """A text, or a field that can only be read, with what is in it."""
    name, value = control.label, " ".join(control.value.split())
    return f"{name}: {value}" if name and value and value != name else name or value


def _line(number: int, control: Control, letters: int) -> str:
    word = "page" if control.long else _WORDS.get(control.role, control.role)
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
    return f"{said} ({control.state})" if control.state in {"on", "off", "mixed", "chosen"} else said


def _ends(text: str, letters: int) -> str:
    """A long text as its beginning and its end, which is where one goes on writing."""
    return text if len(text) <= letters else f"{text[: letters // 2].rstrip()}\n[…]\n{text[-letters // 2 :].lstrip()}"
