"""From a sentence to the words that the rules work with.

People write one meaning in many ways: `ouvre-le`, `7ellha`, `وقلب`, `n9s`. Here each word gets one meaning and one
spelling, and keeps its position, so the rest of the rules never see the difference.
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz

from nexus.domain.language import arabic, frame, things, today, topics, when
from nexus.domain.language import lexicon as lex
from nexus.domain.language.sounds import bones as sound
from nexus.domain.language.text import Word, words
from nexus.domain.language.tongue import speaks_darija
from nexus.domain.language.verbs import begins_an_order, bones, in_darija, stands_in_darija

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
LISTED = lex.VOCABULARY | topics.VOCABULARY | when.VOCABULARY | today.VOCABULARY | things.VOCABULARY | frame.SMALL


def _one_spelling(listed: frozenset[str]) -> dict[str, str]:
    """For words that differ only in how they are written, the spelling to use: a Darija one, and the shortest."""
    found: dict[str, str] = {}
    by_choice = sorted(listed, key=lambda word: (not _HAS_DIGIT.search(word), word not in lex.DARIJA, len(word), word))
    for word in by_choice:
        if len(kept := bones(word)) >= 3:
            found.setdefault(kept, word)
    return found


# One spelling for each word of the lists, found by its long vowels and its consonants.
_WRITTEN = _one_spelling(LISTED)
# Typed in Latin letters, only a word with a digit in it is Darija for certain.
_SPELLING = {kept: word for kept, word in _WRITTEN.items() if _HAS_DIGIT.search(word)}
# The names of things are written by their sound: `الباكاند`, `السيرفور`, `الداتاباز`.
_NOUNS: dict[str, list[str]] = {}
for _noun in sorted((lex.NOUNS | topics.NOUNS | today.NOUNS) - frame.SMALL):
    if len(_kept := sound(_noun)) >= 4 or (len(_kept) == 3 and len(_noun) <= 7):
        _NOUNS.setdefault(_kept, []).append(_noun)


_NOT_DONE = re.compile(r"(ma)?(.{2,}?)(?:chi|ch|sh|x)")
_ONGOING = re.compile(r"k[tny](?=..)")


@dataclass(frozen=True, slots=True)
class Tokens:
    words: tuple[Word, ...]
    darija: bool
    # Whether names were spelled letter by letter from Arabic, which leaves only their consonants to compare.
    spelled: bool


def tokens_of(text: str, knows: Callable[[str], bool] = lambda key: False) -> Tokens:
    """`knows` says whether a word is the name of something, so it is not taken apart."""
    in_arabic = arabic.is_arabic(text)
    raw = _letter_by_letter(words(text), knows) if in_arabic else words(text)
    darija = in_arabic or speaks_darija(raw)
    found: list[Word] = []
    for word in raw:
        if darija and (undone := _refused(word, found)):
            found += undone
            continue
        for part in _parts(word, darija, knows):
            found.append(_spelled_as_listed(part, darija, knows))
    return Tokens(tuple(found), darija, in_arabic)


def _letter_by_letter(raw: list[Word], knows: Callable[[str], bool]) -> list[Word]:
    """`في اس كود` → one name. Letters said one by one are written as small words, and only together do they name
    something. The name has to be a long one: four consonants do not come together by chance."""
    found: list[Word] = []
    index = 0
    while index < len(raw):
        for size in (4, 3, 2):
            run = raw[index : index + size]
            if len(run) < size or not all(arabic.is_arabic(word.text) for word in run):
                continue
            name = "".join(arabic.spelled(word.text) for word in run)
            if (
                len(sound(name)) >= 4
                and knows(name)
                and not any(knows(word.key) or in_darija(word.key) for word in run)
            ):
                found.append(Word(" ".join(word.text for word in run), name, run[0].start, run[-1].end))
                index += size
                break
        else:
            found.append(raw[index])
            index += 1
    return found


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
    if darija and (bare := _without_article(word)):
        return bare
    return _untied(word) or (_without_end(word, knows) if darija or _HAS_DIGIT.search(word.key) else [word])


def _without_article(word: Word) -> list[Word]:
    """`l-musique` → `l` `musique`. `l-backend` is in the lists as it stands."""
    key = word.key
    if not key.startswith("l-") or key in LISTED or key[2:] not in LISTED or len(key) != len(word.text):
        return []
    return [
        Word(word.text[:1], "l", word.start, word.start + 1),
        Word(word.text[2:], key[2:], word.start + 2, word.end),
    ]


def _without_small_word(word: Word, knows: Callable[[str], bool]) -> list[Word]:
    """`وقلب` → `w` `9lb`, when what is left is a verb, a name or a word of the lists, and the whole is none."""
    if not arabic.may_be_tied(word.text) or in_darija(word.key) or knows(word.key) or word.key in LISTED:
        return [word]
    rest = arabic.latin(word.text[1:])
    in_lists = len(word.text) >= 4 and arabic.listed(word.text[1:]) is not None
    if not (in_darija(rest) or knows(rest) or in_lists):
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
        or stands_in_darija(key)
        or knows(key)
        or key in LISTED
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
    """A Darija word written another way (`n9s`, `هبط`, `الباكاند`) is brought to the spelling the lists use."""
    if not darija or word.is_break or begins_an_order(word.key) or word.key in LISTED:
        return word
    if arabic.is_arabic(word.text):
        listed = _from_arabic(word.key, knows)
    else:
        # Typed in Latin letters, only the digits say that a word is Darija: `n9s` is `n9es`, `for` is not `far`.
        listed = _SPELLING.get(bones(word.key)) if _HAS_DIGIT.search(word.key) else None
    return Word(word.text, listed, word.start, word.end) if listed else word


def _from_arabic(key: str, knows: Callable[[str], bool]) -> str | None:
    """The word of the lists that these Arabic letters spell, if they spell one."""
    if knows(key):
        return None
    if listed := _WRITTEN.get(bones(key)):
        return listed
    # `كتسمعني`: what is being done begins with `ka`, and Arabic letters do not write its vowel.
    if _ONGOING.match(key) and (listed := _WRITTEN.get(bones("ka" + key[1:]))):
        return listed
    if in_darija(key) or not (nouns := _NOUNS.get(sound(key))):
        return None
    # `disk` and `disque` sound the same. The one that is written most like it is the one that was said.
    return max(nouns, key=lambda noun: fuzz.ratio(key, noun))
