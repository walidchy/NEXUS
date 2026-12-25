"""From a sentence to the words that the rules work with.

People write one meaning in many ways: `ouvre-le`, `7ellha`, `وقلب`, `n9s`. Here each word gets one meaning and one
spelling, and keeps its position, so the rest of the rules never see the difference.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from nexus.domain.language import arabic, frame, topics
from nexus.domain.language import lexicon as lex
from nexus.domain.language.text import Word, words
from nexus.domain.language.tongue import speaks_darija
from nexus.domain.language.types import Language
from nexus.domain.language.verbs import begins_an_order, bones, in_darija

# What French ties to a verb with a hyphen, and Darija sometimes too.
_TIED = frozenset(
    [
        "le",
        "la",
        "les",
        "moi",
        "nous",
        "lui",
        "toi",
        "vous",
        "y",
        "en",
        "l",
        "li",
        "lia",
        "liya",
        "ha",
        "h",
        "ho",
        "hom",
        "t",
        "il",
        "ils",
        "elle",
        "on",
        "tu",
    ]
)
_WHOLE = frozenset({"est-ce", "qu'est-ce", "l-pc", "l-micro"})
# What Darija writes at the end of a verb: the thing it is about, and the person it is for.
_ENDS = {
    "ha": "ha",
    "ho": "ha",
    "ouh": "ha",
    "ou": "ha",
    "h": "ha",
    "o": "ha",
    "hom": "hom",
    "liya": "liya",
    "lia": "liya",
}
_ENDS |= {"li": "liya", "lina": "liya"}
_HAS_DIGIT = re.compile(r"[379]")
_LISTED = topics.VOCABULARY | frame.SMALL | lex.HINTS[Language.DARIJA] | lex.MUSIC_WORDS
# One spelling for each Darija word of the lists, found by its consonants.
_SPELLING = {
    bones(word): word for word in sorted(_LISTED, key=len) if _HAS_DIGIT.search(word) and len(bones(word)) >= 3
}


_NOT_DONE = re.compile(r"(ma)?(.{2,}?)(?:chi|ch|sh|x)")


@dataclass(frozen=True, slots=True)
class Tokens:
    words: tuple[Word, ...]
    darija: bool
    # Whether names were spelled letter by letter from Arabic, which leaves only their consonants to compare.
    spelled: bool


def tokens_of(text: str, knows: Callable[[str], bool] = lambda key: False) -> Tokens:
    """`knows` says whether a word is the name of something, so it is not taken apart."""
    raw = words(text)
    in_arabic = arabic.is_arabic(text)
    darija = in_arabic or speaks_darija(raw)
    found: list[Word] = []
    for word in raw:
        if darija and (undone := _refused(word, found)):
            found += undone
            continue
        for part in _parts(word, darija, knows):
            found.append(_spelled_as_listed(part, darija, knows))
    return Tokens(tuple(found), darija, in_arabic)


def _refused(word: Word, before: list[Word]) -> list[Word]:
    """`ma t7ellch` and `mat7ellch` → `not` `t7ell`: Darija says no on both sides of the verb."""
    match = _NOT_DONE.fullmatch(word.key)
    if not match or not (match.group(1) or (before and before[-1].key == "ma")) or not in_darija(match.group(2)):
        return []
    if not match.group(1):
        said = before.pop()
        return [Word(said.text, "not", said.start, said.end), Word(word.text, match.group(2), word.start, word.end)]
    cut = word.start + 1
    return [Word(word.text[:1], "not", word.start, cut), Word(word.text[1:], match.group(2), cut, word.end)]


def _parts(word: Word, darija: bool, knows: Callable[[str], bool]) -> Sequence[Word]:
    if arabic.is_arabic(word.text):
        first = _without_small_word(word, knows)
        return [*first[:-1], *_without_end(first[-1], knows)]
    return _untied(word) or (_without_end(word, knows) if darija or _HAS_DIGIT.search(word.key) else [word])


def _without_small_word(word: Word, knows: Callable[[str], bool]) -> list[Word]:
    """`وقلب` → `w` `9lb`, when what is left is a verb or a name and the whole is neither."""
    if not arabic.may_be_tied(word.text) or in_darija(word.key) or knows(word.key):
        return [word]
    rest = arabic.latin(word.text[1:])
    if not (in_darija(rest) or knows(rest)):
        return [word]
    cut = word.start + 1
    return [
        Word(word.text[0], arabic.latin(word.text[0]), word.start, cut),
        Word(word.text[1:], rest, cut, word.end),
    ]


def _without_end(word: Word, knows: Callable[[str], bool]) -> list[Word]:
    """`7ellha` → `7ell` `ha`. A verb that is in the lists as it stands stays whole."""
    key = word.key
    if (
        begins_an_order(key)
        or knows(key)
        or "-" in key
        or (len(key) != len(word.text) and not arabic.is_arabic(word.text))
    ):
        return [word]
    for end, meaning in _ENDS.items():
        stem = key[: -len(end)]
        if key.endswith(end) and len(stem) >= 2 and in_darija(stem) and (len(stem) >= 3 or len(end) >= 2):
            cut = min(word.end - 1, word.start + max(1, round(len(word.text) * len(stem) / len(key))))
            at = cut - word.start
            return [Word(word.text[:at], stem, word.start, cut), Word(word.text[at:], meaning, cut, word.end)]
    return [word]


def _untied(word: Word) -> list[Word]:
    """`ouvre-le` → `ouvre` `le`, `peux-tu` → `peux` `tu`. `front-end` and `sentinel-ai` stay whole."""
    parts = word.key.split("-")
    if len(parts) < 2 or len(word.key) != len(word.text) or begins_an_order(word.key) or word.key in _WHOLE:
        return []
    if not (begins_an_order(parts[0]) or parts[0] in frame.SMALL) or not all(part in _TIED for part in parts[1:]):
        return []
    found, start = [], word.start
    for part in parts:
        found.append(Word(word.text[start - word.start :][: len(part)], part, start, start + len(part)))
        start += len(part) + 1
    return found


def _spelled_as_listed(word: Word, darija: bool, knows: Callable[[str], bool]) -> Word:
    """A Latin-Darija word written with digits (`n9es`, `7bes`) is brought to the spelling the lists use."""
    if not darija or word.is_break or begins_an_order(word.key) or word.key in _LISTED:
        return word
    # `n9es`, `7bes`, and the same words spelled out of Arabic (نقص → n9s) all meet at one spelling.
    if _HAS_DIGIT.search(word.key):
        listed = _SPELLING.get(bones(word.key))
        return Word(word.text, listed, word.start, word.end) if listed else word
    return word
