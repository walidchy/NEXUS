"""A window as a model reads it: what it says, a short list with numbers, and what can come next.

The model that comes along holds eight thousand tokens, and a dialog of Windows alone has fifty controls. So what cannot be
used is left out, what stands there twice is said once, and the rest is a line each.
"""

import re
from collections.abc import Iterable
from pathlib import Path

from nexus.domain.language.text import brief, fold, keys
from nexus.infrastructure.hands import Control, Window
from nexus.infrastructure.hands.base import WRITABLE
from nexus.tools.desktop import FINAL
from nexus.tools.window import limits

# How many controls get a number, and how many letters of a text are shown: beside a list, and when it was asked for.
LISTED, BESIDE, WHOLE = 30, 300, 2400
# The field of the dialogs of Windows for a file that is saved or opened, and their two buttons.
FILE_FIELD, _FILE_BUTTONS = frozenset({"FileNameControlHost", "1148"}), frozenset({"1", "2"})
_BUTTONS = frozenset({"button", "splitbutton"})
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
_WEIGHT = (WRITABLE, {"checkbox", "radio"}, _BUTTONS | {"tab"}, {"menuitem"})
# What keeps the content of a form, and the menus that options are behind.
_KEEPS = re.compile(
    r"\b(ok|save|add|apply|create|done|start|set|update|enregistrer|sauvegarder|ajouter|appliquer|valider|creer|terminer|"
    r"demarrer)\b|حفظ|إضافة|اضافة|موافق|تطبيق"
)
_OPTIONS = re.compile(r"\b(tools|options|settings|preferences|outils|parametres|reglages)\b|أدوات|خيارات|إعدادات")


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
        return [one for one in kept if one.key in FILE_FIELD | _FILE_BUTTONS or one.role == "combobox"]
    first = sorted(range(len(kept)), key=lambda at: (_weight(kept[at]), at))[:LISTED]
    return [kept[at] for at in sorted(first)]


def _weight(control: Control) -> int:
    return next((place for place, roles in enumerate(_WEIGHT) if control.role in roles), len(_WEIGHT))


def for_a_file(controls: Iterable[Control]) -> bool:
    return any(control.key in FILE_FIELD for control in controls)


def written(window: Window, called: str, seen: list[Control], listed: list[Control], letters: int = BESIDE) -> str:
    """What the window says, and then what can be used, each with its number."""
    names = {control.label for control in listed}
    said = [" ".join(control.name.split()) for control in seen if control.role == "text"]
    text = " · ".join(dict.fromkeys(line for line in said if line and line not in names))
    lines = [f"Window “{brief(window.title, 80)}” of {called}"]
    if text:
        lines.append(f"It says: {brief(text, letters)}")
    lines += [_line(number, control, letters) for number, control in enumerate(listed, start=1)]
    usable = sum(1 for one in seen if one.role != "text" and one.enabled and one.name and one.width > 0)
    if len(listed) == LISTED < usable:
        lines.append(f"({usable - LISTED} more are not listed)")
    return "\n".join(lines)


def _line(number: int, control: Control, letters: int) -> str:
    word = "page" if control.long else _WORDS.get(control.role, control.role)
    said = f"{number}. {word} " + (f"“{brief(control.label, 60)}”" if control.label else "without a name")
    if control.role in WRITABLE:
        held = control.value.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not held:
            return f"{said}: empty"
        return f"{said}:\n{_ends(held, letters)}" if control.long else f"{said}: {brief(' '.join(held.split()), 120)}"
    return f"{said} ({control.state})" if control.state in {"on", "off", "mixed", "chosen"} else said


def _ends(text: str, letters: int) -> str:
    """A long text as its beginning and its end, which is where one goes on writing."""
    return text if len(text) <= letters else f"{text[: letters // 2].rstrip()}\n[…]\n{text[-letters // 2 :].lstrip()}"


# -- what can come next ----------------------------------------------------------------------------
#
# A small model that was only told to go on saved before it had written, and told the user which menu to open. Reminded of
# the request, and with the next call as the last words, it goes on to the end. It is a suggestion: the model decides, and
# the user is asked before anything is changed. These are NEXUS's own words, so what a window says is not repeated in them:
# a button is named by its number.

_SAVED = re.compile(r"\b(save|saved|saves|enregistr\w*|sauvegard\w*|sauvgard\w*)\b|حفظ|سجل")
_AN_OPTION = re.compile(
    r"\b(options?|settings?|preferences?|turn (?:it |the \w+ )?(?:on|off)|enable|disable|activ\w+|desactiv\w+|parametres?|"
    r"reglages?)\b|خيار|إعداد"
)
_TURNED_OFF = re.compile(r"\b(off|disable|desactiv\w+|stop|without|hide|sans|cache\w*)\b")
_TO_WRITE = re.compile(
    r"\b(write|type|add|put|enter|fill|note|ecris\w*|ecrire|ajoute\w*|mets|mettre|saisis|saisir|remplis|remplir|tape\w*|"
    r"note\w*)\b|اكتب|كتب|أضف|زيد"
)
_A_QUESTION = re.compile(
    r"^\W*(what|which|who|when|where|why|is|are|does|did|has|que|quel\w*|qui|quand|ou|pourquoi|est-ce)\b|[?؟]\s*$"
)
# Words of a request that name nothing in a window. “Reset the settings” is not what “in the settings” is about.
_LITTLE = frozenset(
    [
        *("turn", "make", "open", "change", "with", "that", "this", "from", "into", "please", "want", "every", "them"),
        *(
            "window",
            "program",
            "option",
            "options",
            "setting",
            "settings",
            "preferences",
            "enable",
            "disable",
            "activate",
        ),
        *("dans", "avec", "pour", "cette", "fenetre", "programme", "ouvre", "mets", "active", "activer", "desactive"),
        *("desactiver", "parametre", "parametres", "reglage", "reglages"),
    ]
)


def after_a_look(listed: list[Control], home: Path, asked: str) -> str:
    if for_a_file(listed):
        return _the_file(listed, home)
    if _A_QUESTION.search(fold(asked)):
        return f"{_reminded(asked)}Answer it from what this window says."
    fields = [number for number, control in enumerate(listed, start=1) if control.role in WRITABLE]
    write = (
        f"window_write(field: {fields[0] if len(fields) == 1 else 'the number of a field'}, text: …)" if fields else ""
    )
    if _AN_OPTION.search(fold(asked)):
        step = _to_an_option(listed, asked, frozenset())
    elif write and _TO_WRITE.search(fold(asked)):
        step = f"Your next call: {write}"
    else:
        step = f"Take the next step now{f': {write}, or' if write else ':'} window_press(what: a number of this list)"
    return f"Nothing is done yet. {_reminded(asked)}{step}"


def after_writing(listed: list[Control], home: Path, asked: str, file: Path | None) -> str:
    if for_a_file(listed):
        return _the_file(listed, home, file)
    keeps = _first(listed, _BUTTONS, _KEEPS)
    if any(control.long for control in listed) and not keeps:
        if asked and not _SAVED.search(fold(asked)):
            return (
                f"{_reminded(asked)}If something of it is still to be done, do it now. If not, say that it is written."
            )
        return f'It is written, and not saved yet. {_reminded(asked)}Your next call: window_press(what: "ctrl+s")'
    then = f"window_press(what: {keeps})" if keeps else "window_press with the button that keeps it"
    return (
        f"It is written, and not kept yet. {_reminded(asked)}Write what is still missing of it. When nothing is: {then}"
    )


def after_a_press(listed: list[Control], home: Path, asked: str, pressed: frozenset[str]) -> str:
    """`pressed` are the names of what this task has pressed so far."""
    if for_a_file(listed):
        return _the_file(listed, home)
    if _AN_OPTION.search(fold(asked)) and (step := _to_an_option(listed, asked, pressed)):
        return f"{_reminded(asked)}{step}"
    return f"{_reminded(asked)}If something of it is still to be done, do it now, with this list. If all of it is done, say so."


def _to_an_option(listed: list[Control], asked: str, pressed: frozenset[str]) -> str:
    """The way to an option: the box that is named like it, the menu or the page it may be behind, and then what keeps it."""
    numbered = [(number, control) for number, control in enumerate(listed, start=1) if _may_be_suggested(control)]
    wanted = _stems(asked) - _stems(" ".join(_LITTLE))
    likeness, _, number, control = max(
        ((len(wanted & _stems(control.label)), -number, number, control) for number, control in numbered),
        key=lambda found: found[:2],
        default=(0, 0, 0, None),
    )
    if likeness and control:
        done = control.state == ("off" if _TURNED_OFF.search(fold(asked)) else "on")
        if not done and (control.label not in pressed or control.role == "checkbox"):
            return f"Your next call: window_press(what: {_as_said(number, control)})"
        if done and (keeps := _first(listed, _BUTTONS, _KEEPS)):
            return f"{number} is {control.state} now, and not kept yet. Your next call: window_press(what: {keeps})"
        if done:
            return f"{number} is {control.state} now. Say that it is done."
    # Told that it is not in the list, the model gives up. Told where the way goes on, it goes there.
    for number, control in numbered:
        if control.label in pressed:
            continue
        if control.role in _BUTTONS | {"menuitem"} and _OPTIONS.search(fold(control.label)):
            return f"Options are behind a menu here. Your next call: window_press(what: {_as_said(number, control)})"
        if control.role == "tab" and not control.state:
            return f"There is more on the next page. Your next call: window_press(what: {_as_said(number, control)})"
    return ""


def _stems(said: str) -> set[str]:
    """The words that count, by their beginning: “minutes” and “minute” are one."""
    return {word[:5] for word in keys(said) if len(word) > 3}


def _may_be_suggested(control: Control) -> bool:
    """What cannot be undone, and what is never done, is not put into the mouth of a model."""
    return (
        control.role not in WRITABLE and not FINAL.search(fold(control.label)) and not limits.of_control(control.label)
    )


def _reminded(asked: str) -> str:
    return f"The user asked: “{brief(asked, 300)}”. " if asked else ""


def _the_file(listed: list[Control], home: Path, file: Path | None = None) -> str:
    """The dialog that asks for the name of a file: first its name, then its button."""
    button = _first(listed, _BUTTONS, re.compile(""))
    if file:
        return f"Your next call: window_press(what: {button})"
    return (
        "This dialog asks where the file goes. Your next call is window_write, with field 1 and the whole path of the file, "
        f"like {home / 'Desktop' / 'name.txt'}. After that: window_press(what: {button})"
    )


def _first(listed: list[Control], roles: Iterable[str], words: re.Pattern[str]) -> str:
    """The first of these with such a name, the way a tool takes it, or nothing."""
    numbered = enumerate(listed, start=1)
    return next((_as_said(at, one) for at, one in numbered if one.role in roles and words.search(fold(one.label))), "")


def _as_said(number: int, control: Control) -> str:
    """`"4. Save"`: a small model goes on when it reads the name with the number, and stops at a number alone. Whoever
    made the window chose the name, so nothing gets through here but a few plain words."""
    name = control.label.removesuffix("...").strip()
    plain = re.fullmatch(r"[\w' &/-]{1,40}", name) and len(name.split()) <= 5
    return f'"{number}. {name}"' if plain else str(number)
