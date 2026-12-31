"""Orders for the application in front: click, type, press, scroll, switch window."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from nexus.domain.language import arabic
from nexus.domain.language.known import HERE, PROGRAMS, Program
from nexus.domain.language.text import fold, words
from nexus.domain.language.text import keys as keys_of
from nexus.domain.language.verbs import bones

Motion = Literal["click", "type", "press", "scroll", "focus", "minimise", "maximise", "close", "read"]


class Order(BaseModel):
    model_config = ConfigDict(frozen=True)

    motion: Motion
    text: str = ""
    field: str = ""
    amount: int = 1
    # The words to type were given as they are: in quotes, for a field, or after a verb that means nothing else.
    exact: bool = False
    # “Hello in Subject”: the last words are the name of a field, if the window has one that is called so.
    or_into: tuple[str, str] | None = None
    # The program whose window is meant. Empty for the one in front.
    app: str = ""


_CLICK = r"(?:click(?: on)?|tap|select|clique(?:r)?(?: sur)?|appuie sur le bouton|kliki(?: 3la)?|clicki(?: 3la)?|brek 3la|werrek 3la)"
_TYPE = r"(?:type|write|enter|tape|écris|ecris|saisis|kteb|tapi)"
_KEYS_ONLY = re.compile(r"(?:type|enter|tape|saisis|tapi)\b", re.IGNORECASE)
_INTO = r"(?:in|into|in the|dans|f|fi)"
_ENDS_IN = re.compile(
    rf"^(?P<text>.+)\s{_INTO}\s+(?:the |le |la |l')?(?P<place>\S+(?:\s+\S+){{0,3}})$", re.IGNORECASE | re.DOTALL
)
_IN_ONE = re.compile(
    r"^(?P<what>.+)\s(?:in|on|inside|dans|sur|f|fi)\s+(?:the |le |la |l')?(?P<app>\S.*)$", re.IGNORECASE
)
_PRESS = r"(?:press|hit|appuie sur|presse|werrek)"
_KEYS = {
    "enter": "enter",
    "entree": "enter",
    "return": "enter",
    "escape": "esc",
    "esc": "esc",
    "echap": "esc",
    "tab": "tab",
    "space": "space",
    "espace": "space",
    "backspace": "backspace",
    "retour": "backspace",
    "delete": "delete",
    "suppr": "delete",
    "up": "up",
    "haut": "up",
    "down": "down",
    "bas": "down",
    "left": "left",
    "gauche": "left",
    "right": "right",
    "droite": "right",
    "home": "home",
    "end": "end",
    "fin": "end",
    "page down": "pagedown",
    "page up": "pageup",
    "page suivante": "pagedown",
    "page precedente": "pageup",
    "f5": "f5",
    "f11": "f11",
    "f2": "f2",
    "copy": "ctrl+c",
    "copie": "ctrl+c",
    "paste": "ctrl+v",
    "colle": "ctrl+v",
    "save": "ctrl+s",
    "undo": "ctrl+z",
    "redo": "ctrl+y",
    "select all": "ctrl+a",
    "tout selectionner": "ctrl+a",
    "new tab": "ctrl+t",
    "nouvel onglet": "ctrl+t",
    "find": "ctrl+f",
}
# Only these combinations may be sent. None of them closes a program or leaves the desktop.
SHORTCUTS = frozenset(
    {
        *_KEYS.values(),
        "ctrl+n",
        "ctrl+o",
        "ctrl+p",
        "ctrl+x",
        "ctrl+l",
        "ctrl+r",
        "ctrl+tab",
        "ctrl+shift+tab",
        "alt+left",
        "alt+right",
        "shift+tab",
        "ctrl+enter",
        "ctrl+plus",
        "ctrl+minus",
        "ctrl+0",
    }
)

# With full access, any key of the keyboard with Ctrl, Alt and Shift: a program has its own keys, and whoever works in it
# like its user needs them. The Windows key stays out: it belongs to the desktop, not to a program.
# A letter or a number alone is something to write, or the number of a button in the list.
_NAMED_KEY = (
    r"(?:f(?:[1-9]|1[0-2])|enter|esc|tab|space|backspace|delete|up|down|left|right|home|end|pageup|pagedown|plus|minus)"
)
ANY_KEYS = re.compile(rf"(?:(?:ctrl|alt|shift)\+){{1,3}}(?:[a-z0-9]|{_NAMED_KEY})|{_NAMED_KEY}")
# These end something: a program, a tab with what was written in it, a file for good.
ENDS_SOMETHING = frozenset(
    {"alt+f4", "ctrl+w", "ctrl+shift+w", "ctrl+q", "shift+delete", "ctrl+shift+delete", "ctrl+f4"}
)
# With Command in the place of Ctrl a Mac does more with them: it throws a file away, or logs the user out.
if HERE == "darwin":
    ENDS_SOMETHING |= {
        *("ctrl+backspace", "ctrl+alt+backspace", "ctrl+shift+backspace", "ctrl+alt+shift+backspace"),
        *("ctrl+shift+q", "ctrl+alt+shift+q", "ctrl+alt+q", "ctrl+alt+w", "ctrl+alt+esc", "ctrl+alt+shift+esc"),
    }

# Orders that name no key, for the one that every browser and the file manager know.
_PAGE = r"(?:(?: to)? (?:the |this )?(?:previous |last )?page| one page)"
_NAMELESS = tuple(
    (re.compile(rf"^(?:{pattern})$", re.IGNORECASE), keys)
    for keys, pattern in (
        (
            "alt+left",
            rf"(?:go|take me|move) back{_PAGE}?|(?:the )?previous page|(?:la )?page (?:précédente|precedente|d'avant)",
        ),
        (
            "alt+left",
            r"(?:reviens|retourne|va) (?:à|a) la page (?:précédente|precedente|d'avant)|(?:page )?retour|"
            r"(?:go|take me) to the (?:previous|last) page|"
            r"r[ae]?j[ae]?3(?: (?:l[- ]?)?(?:our|ouwer|or|wra|page)(?: li 9bel)?)?",
        ),
        ("alt+right", rf"(?:go|move) forward{_PAGE}?|(?:reviens|va) (?:à|a) la page d'après"),
        ("f5", r"(?:refresh|reload)(?: (?:the |this )?(?:page|tab|site|website|it))?"),
        (
            "f5",
            r"(?:actualise|recharge|rafraîchis|rafraichis)(?: (?:la |cette )?page)?|(?:3awed )?(?:actualisi|refreshi)(?: l-?page)?",
        ),
        (
            "ctrl+t",
            r"(?:open )?(?:a |another )?new tab|(?:ouvre )?(?:un )?nouvel onglet|"
            r"(?:(?:7ell?|fte7)(?: liya)? )(?:chi )?(?:tab|onglet) jdid[a]?",
        ),
        (
            "f11",
            r"(?:go |make it |put it in |enter |exit |leave )?(?:the )?full[ -]?screen(?: mode)?|"
            r"(?:(?:mets|passe|quitte)(?:-(?:le|la|toi))? )?(?:en |le )?plein [ée]cran",
        ),
        (
            "ctrl+tab",
            r"(?:go to |switch to )?(?:the )?next tab|(?:passe à |passe a |va à |va a )?(?:l'|l )?onglet suivant",
        ),
        (
            "ctrl+shift+tab",
            r"(?:go (?:back )?to |switch to )?(?:the )?(?:previous|last) tab|(?:passe à |passe a |va à |va a |reviens à )?(?:l'|l )?onglet (?:précédent|precedent)",
        ),
    )
)

_SPOKEN: tuple[tuple[Motion, str], ...] = (
    (
        "read",
        r"^(?:read|describe|what(?:'s| is) (?:on|in)) (?:the |my |this )?window$|^(?:lis|décris|decris) (?:la|cette) (?:fenêtre|fenetre)$",
    ),
    ("scroll", r"^(?:scroll|scrolli|défile|defile|descends|monte|remonte|hbet|nzel|tle3)\b(?P<text>.*)$"),
    ("click", rf"^{_CLICK}\s+(?P<text>.+)$"),
    ("type", rf"^{_TYPE}\s+(?P<text>.+)$"),
    ("press", rf"^{_PRESS}\s+(?P<text>.+)$"),
    (
        "focus",
        r"^(?:switch to|go back to|focus(?: on)?|bring up|passe (?:à|a|sur)|reviens (?:à|a|sur)|bascule sur|douz l|rje3 l)\s+(?P<text>.+)$",
    ),
    ("minimise", r"^(?:minimi[sz]e|réduis|reduis|sgher)\b(?P<text>.*)$"),
    ("maximise", r"^make (?:the|this|my) window (?:big|bigger|large|larger|full)$"),
    ("maximise", r"^(?:maximi[sz]e|agrandis|kebber)\b(?P<text>.*)$"),
    (
        "close",
        r"^(?:close|ferme|sedd?)(?: liya)?\s+(?P<text>(?:(?:this|the|la|le|l'|l|cette|cet|had|current|my)\s*)*l?-?"
        r"(?:window|tab|onglet|page|fenêtre|fenetre|fenetra|video|vidéo|film)(?: (?:actuelle?|courante?|hadi|hada))?|"
        r"this|that|it|ça|ca|cela|hadchi|hada|hadi)$",
    ),
)
_PATTERNS = tuple((motion, re.compile(pattern, re.IGNORECASE | re.DOTALL)) for motion, pattern in _SPOKEN)
# The Darija words of these orders. Typed in Arabic letters they are brought to this spelling, and what follows
# them stays as it was typed: `كتب سلام` types `سلام`.
_TYPES = frozenset({"kteb", "tapi"})
_DARIJA = {
    bones(word): word
    for word in (
        *("kliki", "brek", "werrek", "hbet", "nzel", "tle3", "sgher", "kebber", "sedd", "9ra", "douz", "rje3", "7el"),
        *(
            "3la",
            "l",
            "liya",
            "had",
            "fenetra",
            "ecran",
            "bezzaf",
            "tab",
            "onglet",
            "page",
            "video",
            "hadchi",
            "li",
            "9bel",
            "jdid",
            "jdida",
            "lour",
            *_TYPES,
        ),
    )
}
_ARTICLE = re.compile(r"(?i)^(?:the|on|le|la|les|l'|l-|un|une|a)\s*")
_THIS = re.compile(
    r"(?i)^(?:(?:this|the|cette|la|had|my)\s+)?"
    r"(?:window|it|fenêtre|fenetre|(?:l-?)?fenetra|l-?fenetre|tab|screen|ال?نافذة|ال?فنيترة|ال?فينيترة)?$"
)


def read(text: str) -> Order | None:
    """The order in a clause, or `None` when it is not one for the application in front."""
    clause = _in_latin(text.strip().rstrip(".!"))
    for pattern, keys in _NAMELESS:
        if pattern.match(clause):
            return Order(motion="press", text=keys)
    for motion, pattern in _PATTERNS:
        match = pattern.match(clause)
        if not match:
            continue
        said = (match.groupdict().get("text") or "").strip()
        if motion == "read":
            return Order(motion="read")
        if motion == "scroll":
            plain = fold(f"{clause}")
            up = any(word in plain for word in ("up", "monte", "haut", "tle3", "top"))
            much = any(word in plain for word in ("page", "a lot", "beaucoup", "bezzaf", "bottom", "top", "bas de"))
            return Order(motion="scroll", amount=(-1 if up else 1) * (3 if much else 1))
        if motion == "close":
            # A browser shows many pages in one window, and only one of them is meant.
            named = re.search(r"(?i)(?P<tab>tab|onglet|page)|window|fen[êe]tr", said)
            return Order(motion="close", text="this" if named is None else "tab" if named["tab"] else "")
        if motion in {"minimise", "maximise"}:
            return Order(motion=motion, text="" if _THIS.match(said) else said)
        if motion == "press":
            if key := _key(said):
                return Order(motion="press", text=key)
            what, app = in_a_program(said) or ("", "")
            if key := _key(what):
                return Order(motion="press", text=key, app=app)
            return Order(motion="click", text=_unquote(_ARTICLE.sub("", said)))
        if motion == "type":
            # The mark at the end of a sentence is no part of a word, and does not come along with them.
            if half := re.match(r"^[\"“«]\s*([^\"”»]+)$", said):
                return Order(motion="type", text=half[1].strip(), exact=True)
            quoted = re.match(rf"^[\"“«]\s*(.+?)\s*[\"”»](?:\s+{_INTO}\s+(?P<field>.+))?$", said, re.DOTALL)
            if quoted:
                field = _field(quoted.group("field"))
                said_of_it = keys_of(field)
                if len(said_of_it) > 4 or any(said_of_it[: len(name)] == name for name in _PROGRAMS):
                    return None  # neither a program nor half a sentence is a field of the window in front
                return Order(motion="type", text=quoted.group(1), field=field, exact=True)
            split = re.match(
                rf"^(.+?)\s+{_INTO}\s+(?:the |le |la |l')?(.+?(?:box|field|bar|champ|zone|barre)(?: .+)?)$",
                said,
                re.IGNORECASE,
            )
            if split:
                return Order(motion="type", text=split.group(1), field=_field(split.group(2)), exact=True)
            ends = _ENDS_IN.match(said)
            return Order(
                motion="type",
                text=said,
                exact=_KEYS_ONLY.match(clause) is not None,
                or_into=(ends["text"], ends["place"]) if ends else None,
            )
        return Order(motion=motion, text=_unquote(_ARTICLE.sub("", said)))
    return None


def in_a_program(said: str) -> tuple[str, str] | None:
    """`7 in calculator` → `7` and `calculator`. Only what NEXUS knows as a program is one."""
    match = _IN_ONE.match(said)
    return (_unquote(match["what"]), match["app"]) if match and program(match["app"]) else None


def program(said: str) -> Program | None:
    return _PROGRAMS.get(keys_of(said))


def _key(said: str) -> str | None:
    return _KEYS.get(fold(_ARTICLE.sub("", said))) or _combination(said)


def _in_latin(clause: str) -> str:
    """`كتب سلام` → `kteb سلام`: the words that open the order as the patterns spell them, the rest untouched."""
    if not arabic.is_arabic(clause):
        return clause
    opening: list[str] = []
    end = 0
    for word in words(clause):
        listed = _DARIJA.get(bones(word.key)) if arabic.is_arabic(word.text) else None
        if listed is None:
            if opening == ["rje3"] and word.text.startswith("ل"):
                # `رجع لكروم`: the "to" is tied to the name.
                return f"rje3 l {clause[word.start + 1 :]}"
            break
        opening.append(listed)
        end = word.end
        if listed in _TYPES:
            break
    return " ".join([*opening, clause[end:].lstrip(" :،")]).strip() if opening else clause


def _unquote(text: str) -> str:
    return text.strip().strip("\"“”«»'").strip()


_PROGRAMS = {keys_of(name): program for program in PROGRAMS for name in (program.name, *program.also)}


def _field(text: str | None) -> str:
    """`the search box` → `search`: the visible name rarely contains the word box."""
    if not text:
        return ""
    cleaned = re.sub(r"(?i)\b(?:the|box|field|bar|champ|zone|barre|de|text|texte|input)\b", " ", text)
    return _ARTICLE.sub("", " ".join(cleaned.split())) or text.strip()


def _combination(said: str) -> str | None:
    """`control shift tab` → `ctrl+shift+tab`, if it is one of the allowed ones."""
    parts = [part for part in re.split(r"[\s+\-]+", fold(said)) if part]
    names = {"control": "ctrl", "ctl": "ctrl", "maj": "shift"}
    combined = "+".join(names.get(part, part) for part in parts)
    return combined if combined in SHORTCUTS else None
