"""What a small model sends to be written on a page, what is typed of it, and what the page shows of it then."""

import re
from collections.abc import Iterable

from nexus.domain.language.text import fold, keys

_QUOTED = re.compile(r"\"([^\"]+)\"|“([^”]+)”|«\s*([^»]+?)\s*»|(?:(?<=\s)|^)['‘](.+?)['’](?=\W|$)")
_ORDER = re.compile(r"\b(?:write|type|add|put|enter|note|ecris|ecrire|ajoute|ajouter|tape|saisis|mets|kteb|ktb|zid)\b")
_WRITES = re.compile(rf"{_ORDER.pattern}(?: [\w-]+){{0,4}} ?:? ?$")
# After these, a name stands in quotes: “save it as 'list.txt'”, “put it in 'Documents'”.
_NAMES = frozenset(
    [
        *("in", "into", "to", "on", "as", "at", "under", "called", "named", "dans", "sur", "sous", "a", "comme"),
        *("appele", "appelee", "nomme", "nommee", "intitule", "intitulee", "f", "fi", "b", "smiytha", "smiyto"),
    ]
)
_UNSEEN = re.compile(r"[\s\u200b-\u200f\u202a-\u202e\u2066-\u2069\u00a0]+")


def only_named(text: str, asked: str) -> bool:
    """“Write a shopping list”, and the page would say “Shopping list”: that is its name, and not the thing."""
    # “Liste des courses” is the name of “une liste de courses” as well.
    name = " ".join("des?" if word in {"de", "des"} else re.escape(word) for word in fold(text).split())
    return (
        bool(name) and re.search(rf"\b(a|an|some|my|the|un|une|des|la|le|ma|mon) {name}(?!\w)", fold(asked)) is not None
    )


def word_for_word(asked: str) -> str:
    """What the user gave in quotes to be written: “add the line 'call the plumber' to my note”. Nothing, when something
    else is in quotes, or more than one thing."""
    found = [*_QUOTED.finditer(asked)]
    if len(found) != 1:
        return ""
    before = asked[: found[0].start()]
    if not _WRITES.search(fold(before)) or keys(before)[-1] in _NAMES:
        return ""
    return next(filter(None, found[0].groups())).strip()


def without_the_order(text: str, asked: str) -> str:
    """Asked to “ajoute du lait et du pain à ma note”, the model writes “ajoute du lait et du pain”. The verb was for NEXUS."""
    said, sent = " ".join(fold(asked).split()), " ".join(fold(text).split())
    order = _ORDER.search(said)
    if not order or not sent.startswith(f"{order[0]} ") or not said.startswith(sent, order.start()):
        return text
    return text if word_for_word(asked) else text.strip()[len(order[0]) :].strip()


def says_of_itself(text: str, names: Iterable[str]) -> bool:
    """Whether a model sends back what a window says about itself: its tabs, “Line 3, Column 1”, “UTF-8”."""
    lines, around = [squeezed(line) for line in text.split("\n") if line.strip()], {squeezed(name) for name in names}
    return len(lines) > 1 and sum(line in around for line in lines) * 2 > len(lines)


def is_the_older(text: str, held: str, asked: str) -> bool:
    """Whether something new is only what the page holds from the last time, line by line. What the user said counts for
    nothing here: “write a list with bread and salt” may well be that list."""
    said = squeezed(fold(asked))
    own = [item for item in _items(text) if item not in said]
    return len(own) > 1 and {*own} <= {*_items(held)}


def _items(text: str) -> list[str]:
    """Its lines without what stands in front of them in a list."""
    return [item for line in text.splitlines() if (item := squeezed(fold(line)).strip("-*•[]."))]


def what_is_new(text: str, held: str) -> str:
    """What is typed at the end of a page. A small model often sends all of the page, with its own line at the end."""
    held = held.replace("\r\n", "\n").replace("\r", "\n")
    old = squeezed(held)
    if not old:
        return text
    if squeezed(text).startswith(old):
        left, place = len(old), 0
        while left:
            left -= len(squeezed(text[place]))
            place += 1
        text = text[place:]
        return text.lstrip("\n") if held.endswith("\n") else text
    return text if held.endswith("\n") else f"\n{text}"


def squeezed(text: str) -> str:
    """The letters alone: a program may put spaces into a telephone number, and marks nobody sees into a name."""
    return _UNSEEN.sub("", text)
