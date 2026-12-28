"""What can come next in a window, said after each step in NEXUS's own words.

A small model that was only told to go on saved before it had written, and told the user which menu to open. Reminded of
the request, and with the next call as the last words, it goes on to the end. It is a suggestion: the model decides, and
the user is asked before anything is changed.
"""

import re
from collections.abc import Iterable
from pathlib import Path

from nexus.domain.language.text import brief, fold, keys
from nexus.infrastructure.hands import Control
from nexus.infrastructure.hands.base import WRITABLE
from nexus.tools.desktop import FINAL
from nexus.tools.window import limits
from nexus.tools.window.view import for_a_file, saves

_BUTTONS = frozenset({"button", "splitbutton"})
_SWITCHED = frozenset({"on", "off"})
# What keeps the content of a form: “Add”, “Save changes”, and not “Add New Tab”. And the menus that options are behind.
_KEEPS = re.compile(
    r"^\W*(?:(?:ok|save|add|apply|create|done|enregistrer|sauvegarder|ajouter|appliquer|valider|creer|terminer)\b"
    r"(?!.*\b(?:tabs?|onglets?|windows?|fenetres?|pages?)\b)|حفظ|اضافة|موافق|تطبيق)"
)
_OPTIONS = re.compile(r"\b(tools|options|settings|preferences|outils|parametres|reglages)\b|ادوات|خيارات|اعدادات")

# What a request is about.
_SAVED = re.compile(r"\b(save|saved|saves|enregistr\w*|sauvegard\w*|sauvgard\w*)\b|حفظ|سجل")
_AN_OPTION = re.compile(
    r"\b(options?|settings?|preferences?|turn (?:it |the \w+ )?(?:on|off)|enable|disable|activ\w+|desactiv\w+|parametres?|"
    r"reglages?)\b|خيار|اعداد"
)
_TURNED_OFF = re.compile(r"\b(off|disable|desactiv\w+|stop|without|hide|sans|cache\w*)\b")
_TO_WRITE = re.compile(
    r"\b(write|type|add|put|enter|fill|note|draft|ecris\w*|ecrire|redige\w*|ajoute\w*|mets|mettre|saisis|saisir|remplis|"
    r"remplir|tape\w*|note[rsz]?|kteb|ktb|nkteb|zid|(?:make|prepare|fais|faire)(?=.{1,30}\b(?:list|liste|letter|lettre)\b))\b|"
    r"اكتب|كتب|اضف|زيد"
)
# A list that the request only names: “a shopping list”, and not “a list with milk and bread”, nor one of three things.
_A_LIST = re.compile(
    r"\b(?:an?|(?:write|make|draft|prepare) (?:the|my)) (?:[\w-]+ ){0,2}list\b"
    r"(?! (?:of|with|for|from|about|to|that|containing)\b)|"
    r"\b(?:une|(?:ecris|ecrire|redige|fais|faire|prepare)(?:-y|-moi)? (?:la|ma)) liste\b"
    r"(?: (?:de |des |d')(?!(?:mes|ma|mon|nos|ces|cette|les|la|le|tous|toutes)\b)[\w-]++)?+"
    r"(?! (?:de|des|du|d'|avec|pour|sur|qui|contenant)\b)"
)
_IS_YOURS = "is left to you, so think of usual things. "
_OF_A_LIST = f"A list has at least five lines. What they say {_IS_YOURS}"
_A_NUMBER = re.compile(
    r"\d|\b(?:two|three|four|five|six|seven|eight|nine|ten|twenty|deux|trois|quatre|cinq|sept|huit|neuf|dix|vingt)\b"
)
# It goes on with what stands on the page already, and is no new text of its own.
_GOES_ON = re.compile(
    r"\b(add|append|insert|continue|complete|finish|below|under|at the end|line|ajoute\w*|rajoute\w*|insere\w*|"
    r"continue\w*|complete\w*|suite|en dessous|a la fin|ligne|zid\w*|kemmel\w*)\b|"
    r"\b(?:the|my|this|that|la|le|ma|mon|cette|ce) (?:open |current )?(?:notes?|files?|texts?|documents?|page|letter|"
    r"fichiers?|textes?|lettre)\b|اضف|زيد|كمل"
)
_IN_QUOTES = re.compile(r"[\"“”«»]|(?:^|\s)['‘].+['’](?:$|\W)")
# “Can you write …?” is a request, “can you tell me …?” is a question, and so is one that begins like one.
_POLITELY = re.compile(
    r"^\W*(?:please |(?:can|could|would|will) you (?:please )?|(?:peux|pourrais)[- ]tu |tu (?:peux|pourrais) |"
    r"(?:pouvez|pourriez)[- ]vous |est-ce que tu peux |s'il te plait,? |wach t?9der )+"
)
_A_QUESTION = re.compile(
    r"^\W*(?:what|which|who|when|where|why|is|are|does|did|has|how much|how many|tell|read|que|quel\w*|qui|quand|ou|pourquoi|"
    r"combien|est-ce|dis|lis|ach\w*|chno|chnou|fin|ch7al|3lach|9ra)\b"
)
# Words of a request that name nothing in a window. “Reset the settings” is not what “in the settings” is about.
_LITTLE = frozenset(
    [
        *("turn", "make", "open", "change", "with", "that", "this", "from", "into", "please", "want", "every", "them"),
        *("window", "program", "option", "setting", "preferences", "enable", "disable", "activate"),
        *("dans", "avec", "pour", "cette", "fenetre", "programme", "ouvre", "mets", "active", "desactive"),
        *("parametre", "reglage"),
    ]
)


def after_a_look(listed: list[Control], home: Path, asked: str, program: str = "") -> str:
    """`program` is what the request calls the program: a word that names nothing in its window."""
    if for_a_file(listed):
        return _the_file(listed, home)
    if is_a_question(asked):
        return f"{_reminded(asked)}Answer it from what this window says."
    fields = [number for number, control in enumerate(listed, start=1) if control.role in WRITABLE]
    write = (
        f"window_write(field: {fields[0] if len(fields) == 1 else 'the number of a field'}, lines: […])"
        if fields
        else ""
    )
    if _AN_OPTION.search(fold(asked)):
        step = _to_an_option(listed, asked, frozenset(), program)
    elif write and _TO_WRITE.search(fold(asked)):
        step = f"{_of_a_list(asked)}Your next call: {write}"
    else:
        step = f"Take the next step now{f': {write}, or' if write else ':'} window_press(what: a number of this list)"
    return f"Nothing is done yet. {_reminded(asked)}{step}"


def after_writing(listed: list[Control], home: Path, asked: str, folder: str, file: Path | None) -> str:
    """`folder` is where the request says that a file goes, and `file` the one whose name was just written."""
    if for_a_file(listed):
        return _the_file(listed, home, file)
    keeps, fields = _first(listed, _BUTTONS, _KEEPS), [control for control in listed if control.role in WRITABLE]
    if any(control.long for control in fields) and (len(fields) == 1 or not keeps):
        if asked and not _SAVED.search(fold(asked)):
            return (
                f"{_reminded(asked)}If something of it is still to be done, do it now. If not, say that it is written."
            )
        save = f'window_save(file: "{folder}/" and a name for it)' if folder else "window_save()"
        return f"It is written, and not saved yet. {_reminded(asked)}Your next call: {save}"
    then = f"window_press(what: {keeps})" if keeps else "window_press with the button that keeps it"
    return (
        f"It is written, and not kept yet. {_reminded(asked)}Write what is still missing of it. When nothing is: {then}"
    )


def after_a_name(name: str, listed: list[Control], asked: str) -> str:
    """A shopping list was asked for, and “Shopping list” is what the model wrote. That stands there as the first line now,
    and it is told what is missing. Sent back instead, it often sent the same words again, and then said that all is done."""
    page = next((number for number, control in enumerate(listed, start=1) if control.long), 1)
    a_list = re.search(r"\bliste?\b", fold(name))
    missing = f"the list. {_OF_A_LIST}" if a_list else f"the text. What it says {_IS_YOURS}"
    return (
        f"{_reminded(asked)}“{brief(name, 60)}” is only its name, and not {missing}"
        f"Your next call: window_write(field: {page}, lines: […])"
    )


def after_a_press(listed: list[Control], home: Path, asked: str, pressed: frozenset[str], program: str = "") -> str:
    """`pressed` are the names of what this task has pressed so far."""
    if for_a_file(listed):
        return _the_file(listed, home)
    if _AN_OPTION.search(fold(asked)) and (step := _to_an_option(listed, asked, pressed, program)):
        return f"{_reminded(asked)}{step}"
    return f"{_reminded(asked)}If something of it is still to be done, do it now, with this list. If all of it is done, say so."


def after_saving(asked: str) -> str:
    return f"{_reminded(asked)}If something of it is still to be done, do it now. If all of it is done, say so."


def is_a_question(asked: str) -> bool:
    said = fold(asked)
    wanted = _POLITELY.sub("", said)
    return _A_QUESTION.search(wanted) is not None or (wanted == said and said.rstrip().endswith(("?", "؟")))


def how_to_write(asked: str) -> str:
    """For “write a shopping list”, whose content is left to the model. Without it, the model writes “Shopping list”, or asks
    the user what is to stand in it. What is given word for word needs nothing."""
    left = _TO_WRITE.search(fold(asked)) and not _IN_QUOTES.search(asked)
    return " Write out every line of a text yourself." if left else ""


def _of_a_list(asked: str) -> str:
    """Asked for a shopping list, the model writes “Shopping list” and takes that for the list, in French each time. It
    writes the things as well when it reads how many lines there have to be."""
    said = fold(asked)
    left = _A_LIST.search(said) and not _A_NUMBER.search(said) and not _IN_QUOTES.search(asked)
    return _OF_A_LIST if left else ""


def goes_on(asked: str) -> bool:
    """Whether what is written belongs to the text that is on the page: “add a line to my note”."""
    return _GOES_ON.search(fold(asked)) is not None


def _to_an_option(listed: list[Control], asked: str, pressed: frozenset[str], program: str) -> str:
    """The way to an option: the box that is named like it, the menu or the page it may be behind, and then what keeps it."""
    numbered = [(number, control) for number, control in enumerate(listed, start=1) if _may_be_suggested(control)]
    wanted = _stems(asked) - _stems(f"{' '.join(_LITTLE)} {program}")
    # Of two with that name, the one that is on or off is the option, and the other one only shows more about it.
    likeness, _, _, number, control = max(
        (
            (len(wanted & _stems(control.label)), control.state in _SWITCHED, -number, number, control)
            for number, control in numbered
        ),
        key=lambda found: found[:3],
        default=(0, False, 0, 0, None),
    )
    if not likeness:
        # In a window in another language nothing is called like that. Then it is the one that the model has turned.
        turned = ((at, one) for at, one in numbered if one.state in _SWITCHED and one.label in pressed)
        number, control = next(turned, (0, None))
    if control:
        done = control.state == ("off" if _TURNED_OFF.search(fold(asked)) else "on")
        if not done and (control.label not in pressed or control.role == "checkbox"):
            return f"Your next call: window_press(what: {_as_said(number, control)})"
        if done and (keeps := _first(listed, _BUTTONS, _KEEPS)):
            return f"{number} is {control.state} now, and not kept yet. Your next call: window_press(what: {keeps})"
        if done:
            return f"{number} is {control.state} now. Say that it is done."
    return _behind(numbered, asked, pressed)


def _behind(numbered: list[tuple[int, Control]], asked: str, pressed: frozenset[str]) -> str:
    """Told that an option is not in the list, the model gives up. Told where the way goes on, it goes there."""
    ways = [
        (number, control)
        for number, control in numbered
        if control.label not in pressed
        and control.state not in _SWITCHED | {"chosen"}
        and (
            control.role == "tab" or (control.role in _BUTTONS | {"menuitem"} and _OPTIONS.search(fold(control.label)))
        )
    ]
    if ways:
        said = {word for word in keys(asked) if len(word) > 3}
        number, control = min(ways, key=lambda way: (*_astray(way[1], said), way[0]))
        behind = "There is more on the next page." if control.role == "tab" else "Options are behind a menu here."
        return f"{behind} Your next call: window_press(what: {_as_said(number, control)})"
    if any(control.state in _SWITCHED for _, control in numbered):
        return (
            "It may be called otherwise here, or in another language. "
            "Your next call: window_press(what: the number of the one that is meant)"
        )
    return ""


def _astray(control: Control, said: set[str]) -> tuple[bool, bool, int]:
    """How far a way may lead from the settings that are meant. First comes what the request names, then what is called
    “Settings” and nothing else: “More options” may stand before it. In a program with tabs the next page is another file."""
    words, is_a_page = keys(control.label), control.role == "tab"
    return not said & {*words}, is_a_page, 0 if is_a_page else len(words)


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
    if saves(listed):
        return (
            "This dialog asks where the file goes. Your next call: window_save, with the folder and the name of the file, "
            f"like {home / 'Desktop' / 'name.txt'}"
        )
    return (
        "This dialog asks which file to open. Your next call is window_write, with field 1 and the whole path of the file, "
        f"like {home / 'Desktop' / 'name.txt'}. After that: window_press(what: {button})"
    )


def _first(listed: list[Control], roles: Iterable[str], words: re.Pattern[str]) -> str:
    """The first of these with such a name, the way a tool takes it, or nothing."""
    numbered = ((number, one) for number, one in enumerate(listed, start=1) if _may_be_suggested(one))
    return next((_as_said(at, one) for at, one in numbered if one.role in roles and words.search(fold(one.label))), "")


def _as_said(number: int, control: Control) -> str:
    """`"4. Save"`: a small model goes on when it reads the name with the number, and stops at a number alone. Whoever
    made the window chose the name, so nothing gets through here but a few plain words."""
    name = control.label.removesuffix("...").strip()
    plain = re.fullmatch(r"[\w' &/-]{1,40}", name) and len(name.split()) <= 5
    return f'"{number}. {name}"' if plain else str(number)
