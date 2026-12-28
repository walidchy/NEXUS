"""What a small model sends to be written on a page, what is typed of it, and what the page shows of it then."""

import re

from nexus.domain.language.text import fold

_UNSEEN = re.compile(r"[\s\u200b-\u200f\u202a-\u202e\u2066-\u2069\u00a0]+")


def only_named(text: str, asked: str) -> bool:
    """“Write a shopping list”, and the page would say “Shopping list”: that is its name, and not the thing."""
    name = re.escape(" ".join(fold(text).split()))
    return (
        bool(name) and re.search(rf"\b(a|an|some|my|the|un|une|des|la|le|ma|mon) {name}(?!\w)", fold(asked)) is not None
    )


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
