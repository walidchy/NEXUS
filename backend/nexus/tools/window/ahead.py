"""What can come next in a window, said after each step in NEXUS's own words.

A small model that was only told to go on saved before it had written, and told the user which menu to open. Reminded of
the request, and with the next call as the last words, it goes on to the end. It is a suggestion: the model decides, and
the user is asked before anything is changed.
"""

import json
import re
from collections.abc import Iterable
from pathlib import Path

from nexus.domain.language.text import brief, fold, keys
from nexus.infrastructure.hands import Control
from nexus.infrastructure.hands.base import WRITABLE
from nexus.tools.desktop import FINAL
from nexus.tools.window import limits
from nexus.tools.window.texts import word_for_word
from nexus.tools.window.view import for_a_file, saves

_BUTTONS = frozenset({"button", "splitbutton"})
_SWITCHED = frozenset({"on", "off"})
# What keeps the content of a form: “Add”, “Save changes”, and not “Add New Tab”. And the menus that options are behind.
_KEEPS = re.compile(
    r"^\W*(?:(?:ok|save|add|apply|create|done|enregistrer|sauvegarder|ajouter|appliquer|valider|creer|terminer)\b"
    r"(?!.*\b(?:tabs?|onglets?|windows?|fenetres?|pages?)\b)|حفظ|اضافة|موافق|تطبيق)"
)
_OPTIONS = re.compile(r"\b(tools|options|settings|preferences|outils|parametres|reglages)\b|ادوات|خيارات|اعدادات")

# A message of a program that has not done what its button is for. “No further action is required” is none of these.
_REFUSES = re.compile(
    r"\b(required|mandatory|missing|must|needed|invalid|not valid|incorrect|wrong|error|fail(?:ed|s|ure)?|cannot|can't|"
    r"(?:could|did|was|were) ?n[o']t|unable|not found|already (?:exists?|used|taken|in use)|too (?:long|short|many|big|large)|"
    r"please (?:enter|fill|choose|select)|obligatoires?|requis\w*|manqu\w+|doi(?:t|vent)|ne (?:peut|peuvent|put) |"
    r"pas (?:pu|ete)|invalides?|non valides?|incorrect\w*|erreur|echec|echoue\w*|impossible|introuvable|existe deja|"
    r"deja (?:utilise|pris)\w*|"
    r"veuillez (?:saisir|remplir|choisir|entrer|indiquer))\b|مطلوب|خطا|غير صحيح|يجب|تعذر"
)
_NO_NEED = re.compile(r"\b(?:no|aucune?)\b[^.!?]*")
# A field that finds something, and keeps nothing.
_FINDS = re.compile(r"\b(search|find|filter|recherche\w*|cherche\w*|filtre\w*)\b|بحث")
# A number of a telephone, an account, a street: “06 12 34 56 78”.
_LONG_NUMBER = re.compile(r"\d(?:[ .-]?\d){3,}")

# What a request is about.
_SAVED = re.compile(r"\b(save|saved|saves|enregistr\w*|sauvegard\w*|sauvgard\w*)\b|حفظ|سجل")
_AN_OPTION = re.compile(
    r"\b(options?|settings?|preferences?|turn (?:it |the \w+ )?(?:on|off)|enable|disable|activ\w+|desactiv\w+|parametres?|"
    r"reglages?)\b|خيار|اعداد"
)
_TURNED_OFF = re.compile(r"\b(off|disable|desactiv\w+|stop|without|hide|sans|cache\w*)\b")
_TO_WRITE = re.compile(
    r"\b(write|type|add|put|enter|fill|draft|ecris\w*|ecrire|redige\w*|ajoute\w*|mets|mettre|saisis|saisir|remplis|remplir|"
    r"tape\w*|kteb|ktb|nkteb|zid|(?:make|take|prepare|prends|prendre|fais|faire)(?=.{1,30}\b(?:list|liste|letter|lettre|note)\b)"
    r")\b|(?:^|\b(?:and|to|please|et|de) )note[rsz]?\b|اكتب|كتب|اضف|زيد"
)
# “Start a new empty note” is about a page, and nothing is to be written on it.
_A_NEW_PAGE = re.compile(
    r"\b(?:new|empty|blank|clean)\b.{0,20}\b(?:notes?|page|document|file|tab|sheet)\b|"
    r"\b(?:nouvel\w*|autre)\b.{0,20}\b(?:note|page|document|fichier|onglet|feuille)\b|"
    r"\b(?:note|page|document|fichier|onglet|feuille|wer9a|wra9)\b.{0,12}\b(?:vide|vierge|jdid\w*|khaw\w*)\b"
)
# A list that the request only names: “a shopping list”, and not “a list with milk and bread”, nor one of three things.
_A_LIST = re.compile(
    r"\b(?:an?|(?:write|make|draft|prepare) (?:the|my)) (?:[\w-]+ ){0,2}list\b"
    r"(?! (?:of|with|for|from|about|to|that|containing)\b)|"
    r"\b(?:une|(?:ecris|ecrire|redige|fais|faire|prepare)(?:-y|-moi)?(?: dedans)? (?:la|ma)) liste\b"
    r"(?: (?:de |des |d')(?!(?:mes|ma|mon|nos|ces|cette|les|la|le|tous|toutes)\b)[\w-]++)?+"
    r"(?! (?:de|des|du|d'|avec|pour|sur|qui|contenant)\b)"
)
# “Save” was pressed, nothing moved, and the model said that it is saved. These stand last, because the last words count.
_CANNOT_SEE = "and that you cannot see whether it has worked."
PRESSED = f"But nothing in the window shows that this has worked. Say that you have pressed it, {_CANNOT_SEE}"
SAVED = f"But nothing in the window shows that it is saved. Say that you have tried to save it, {_CANNOT_SEE}"
# Notepad comes up with the list of the last time. Asked for a list, the model wrote the same one again.
_OLDER = "What stands there is older and stays as it is, so write something else. "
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


def after_a_look(listed: list[Control], home: Path, asked: str, program: str = "", folder: str = "") -> str:
    """`program` is what the request calls the program: a word that names nothing in its window. `folder` is where it says
    that a file goes."""
    if for_a_file(listed):
        return _the_file(listed, home)
    if is_a_question(asked):
        way = _to_an_option(listed, asked, frozenset(), program) if _AN_OPTION.search(fold(asked)) else ""
        return f"{_reminded(asked)}{way or 'Answer it from what this window says.'}"
    if not listed:
        # Some programs draw their buttons themselves, and tell Windows nothing about them.
        return (
            "It cannot be done. Say that you see no button and no field in this window, and that the user has to do it."
        )
    fields = _to_fill(listed)
    write, form = _to_write(asked, fields), len(fields) > 1
    begin = "Nothing is done yet."
    if _AN_OPTION.search(fold(asked)):
        step = _to_an_option(listed, asked, frozenset(), program)
    elif form and _TO_WRITE.search(fold(asked)):
        begin = "Nothing is done yet, and it can be done in this window."
        step = f"Every field takes only its own part of it. Your next call: {write}"
    elif write and _TO_WRITE.search(fold(asked)):
        older = _OLDER if fields[0][1].long and fields[0][1].value.strip() and not goes_on(asked) else ""
        step = f"{older}{_of_a_list(asked)}Your next call: {write}"
    elif _A_NEW_PAGE.search(fold(asked)):
        step = 'Your next call: window_press(what: "ctrl+n")'
    elif _SAVED.search(fold(asked)) and any(control.long for control in listed):
        step = f"Your next call: {_to_save(folder)}"
    else:
        step = f"Take the next step now{f': {write}, or' if write else ':'} window_press(what: a number of this list)"
    return f"{begin} {_reminded(asked)}{step}"


def after_writing(
    listed: list[Control], home: Path, asked: str, folder: str, file: Path | None, unsaved: bool = False
) -> str:
    """`folder` is where the request says that a file goes, and `file` the one whose name was just written. `unsaved` is
    whether the window shows that it is not saved: right after another request had saved it, the model said that it is."""
    if for_a_file(listed):
        return _the_file(listed, home, file)
    keeps, fields = _first(listed, _BUTTONS, _KEEPS), [control for control in listed if control.role in WRITABLE]
    if any(control.long for control in fields) and (len(fields) == 1 or not keeps):
        if asked and not _SAVED.search(fold(asked)):
            end = "say that it is written, and that it is not saved yet." if unsaved else "say that it is written."
            return f"{_reminded(asked)}If something of it is still to be done, do it now. If not, {end}"
        return f"It is written, and not saved yet. {_reminded(asked)}Your next call: {_to_save(folder)}"
    then = f"window_press(what: {keeps})" if keeps else "window_press with the button that keeps it"
    return (
        f"It is written, and not kept yet. {_reminded(asked)}Write what is still missing of it. When nothing is: {then}"
    )


def _to_save(folder: str) -> str:
    return f'window_save(file: "{folder}/" and a name for it)' if folder else "window_save()"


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


def after_a_question(asked: str) -> str:
    """The program asks something before it goes on: “Do you want to save changes to Untitled?”"""
    return (
        f"{_reminded(asked)}It is not done yet: the program asks something first. If the request says what to answer, press "
        "that. If it does not, tell the user what the program asks, and let the user choose."
    )


def keeps(control: Control) -> bool:
    """Whether this is the button that keeps what a form holds."""
    return control.role in _BUTTONS and _KEEPS.search(fold(control.label)) is not None


def refuses(said: str) -> bool:
    """Whether a message of a program says that something is missing or wrong: “The name and the number are needed.”"""
    return _REFUSES.search(_NO_NEED.sub("", fold(said))) is not None


def after_a_refusal(listed: list[Control], asked: str, held: str) -> str:
    """`held` is what the fields held when the button was pressed. Told nothing about it, the model pressed “Add”, read
    that the number is missing, and said that all is added. It said the same when it was reminded of the request here."""
    fields = [control.value for control in listed if control.role in WRITABLE]
    written = re.sub(r"\D", "", " ".join(fields) or held)
    if all(re.sub(r"\D", "", number) in written for number in _LONG_NUMBER.findall(asked)):
        return (
            "The program did not do it. Say that it is not done, and why: the message says what is missing or wrong. "
            "Ask the user for that."
        )
    if fields:
        return (
            "It is not done yet. Your next call: window_write(field: the number of the one that is empty, lines: […])"
        )
    button = _first(listed, _BUTTONS, re.compile("")) or '"esc"'
    return f"It is not done yet, and this message says what is missing. Your next call: window_press(what: {button})"


def after_saving(asked: str, instead: str = "") -> str:
    """`instead` is the name it got because the one that was asked for is taken. Told it further up, the model said the other."""
    said = f", and that the file is called “{instead}”, because there was one with the other name" if instead else ""
    return f"{_reminded(asked)}If something of it is still to be done, do it now. If all of it is done, say so{said}."


def in_its_language(said: str, language: str) -> str:
    """After words in English the model answered a request in French in English, and then it also said that something was
    done that was not. Where a call comes next, nothing is answered yet, and the call stays the last thing it reads."""
    return said if language in {"", "English"} or "window_" in said else f"{said} Answer in {language}."


def is_a_question(asked: str) -> bool:
    said = fold(asked)
    wanted = _POLITELY.sub("", said)
    return _A_QUESTION.search(wanted) is not None or (wanted == said and said.rstrip().endswith(("?", "؟")))


def how_to_write(asked: str) -> str:
    """For “write a shopping list”, whose content is left to the model. Without it, the model writes “Shopping list”, or asks
    the user what is to stand in it. What is given word for word needs nothing."""
    left = _TO_WRITE.search(fold(asked)) and not _IN_QUOTES.search(asked)
    if left and goes_on(asked):
        return " Write only what is new."
    return " Write out every line of a text yourself." if left else ""


def _to_fill(listed: list[Control]) -> list[tuple[int, Control]]:
    """The fields with their numbers. Where there are others, the list of fonts above a page and the field that finds
    something are not the ones to begin with."""
    fields = [(number, control) for number, control in enumerate(listed, start=1) if control.role in WRITABLE]
    own = [it for it in fields if it[1].role != "combobox" and not _FINDS.search(fold(it[1].label))]
    return own or fields


def _to_write(asked: str, fields: list[tuple[int, Control]]) -> str:
    """The call that writes, with as much of it as is known. Told only “lines: […]”, the model asked which field is which, or
    said that it cannot do this; and below an open note it wrote the whole list of the window, three times of three."""
    if not fields:
        return ""
    number, control = fields[0]
    if len(fields) > 1:
        called = _as_said(number, control)
        return f"window_write(field: {called}, lines: [what the user said for “{called.strip('"')}”])"
    lines = "[…]"
    if control.long and (exact := word_for_word(asked)):
        lines = json.dumps([exact], ensure_ascii=False)
    elif control.long and control.value.strip() and goes_on(asked):
        lines = "[only what is new]"
    return f"window_write(field: {number}, lines: {lines})"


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
    aim = "off" if _TURNED_OFF.search(fold(asked)) else "on"
    number, control = _the_option(numbered, wanted, pressed)
    if is_a_question(asked):
        # “Is the spelling check on?” is answered, and nothing is turned for it.
        if control and control.state in _SWITCHED:
            return f"{number} is {control.state}. Answer from that."
        return _behind(numbered, asked, pressed)
    if control and control.state == aim:
        # “Turn off autocorrect and spell check” names two, and each of them by its whole name.
        named = ((at, one) for at, one in numbered if (stems := _stems(one.label)) and stems <= wanted)
        left = ((at, one) for at, one in named if one.state in _SWITCHED - {aim} and one.label not in pressed)
        number, control = next(left, (number, control))
    if control and control.state == aim:
        if keeps := _first(listed, _BUTTONS, _KEEPS):
            return f"{number} is {aim} now, and not kept yet. Your next call: window_press(what: {keeps})"
        return f"{number} is {aim} now. Say that it is done."
    if control and (control.label not in pressed or control.role == "checkbox"):
        return f"Your next call: window_press(what: {_as_said(number, control)})"
    if way := _behind(numbered, asked, pressed):
        return way
    if any(one.state in _SWITCHED for _, one in numbered):
        return (
            "It may be called otherwise here, or in another language. "
            "Your next call: window_press(what: the number of the one that is meant)"
        )
    return ""


def _the_option(
    numbered: list[tuple[int, Control]], wanted: set[str], pressed: frozenset[str]
) -> tuple[int, Control | None]:
    """What is named most like it. Of two with that name, the one that is on or off is the option, and the other one only
    shows more about it."""

    def likeness(found: tuple[int, Control]) -> tuple[int, bool, int]:
        number, control = found
        return len(wanted & _stems(control.label)), control.state in _SWITCHED, -number

    best = max(numbered, key=likeness, default=None)
    if best and likeness(best)[0]:
        return best
    # In a window in another language nothing is called like that. Then it is the one that the model has turned.
    return next((it for it in numbered if it[1].state in _SWITCHED and it[1].label in pressed), (0, None))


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
    if not ways:
        return ""
    said = {word for word in keys(asked) if len(word) > 3}
    number, control = min(ways, key=lambda way: (*_astray(way[1], said), way[0]))
    a_page = control.role == "tab"
    if is_a_question(asked):
        where = "on the next page" if a_page else "behind a menu"
        behind = f"Nothing is found yet. The answer is {where} here. Do not send the user there: press it yourself."
    else:
        behind = "There is more on the next page." if a_page else "Options are behind a menu here."
    return f"{behind} Your next call: window_press(what: {_as_said(number, control)})"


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
