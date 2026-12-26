"""Finding the verb of an order in any of its forms: open, opening, ouvrez, ouvrir, t7ell, 7elliya."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from nexus.domain.language.lexicon import VERBS
from nexus.domain.language.text import keys
from nexus.domain.language.types import Language, Verb


@dataclass(frozen=True, slots=True)
class Opening:
    """A verb that opens an order: which one, in which language, and how many words it takes."""

    verb: Verb
    language: Language
    size: int
    # The verb as the lists spell it, where the sentence wrote it another way: `كتب` is `kteb`.
    listed: tuple[str, ...] = ()


_Phrase = tuple[str, ...]
_VOWELS = frozenset("aeiou")
# Darija puts the person before the verb and the object after it, in one word.
# Arabic letters leave the vowel of `ka` out: `كتحل` is spelled `kt7l`.
_BEFORE = ("", "t", "n", "y", "ta", "te", "ti", "ka", "kat", "kan", "kay", "kt", "kn", "ky", "ghadi")
_AFTER = (
    "liya",
    "lia",
    "lya",
    "liha",
    "lih",
    "lina",
    "lna",
    "lik",
    "li",
    "hom",
    "ha",
    "ho",
    "ouh",
    "ou",
    "h",
    "o",
    "i",
    "",
)


def _ongoing(word: str) -> str:
    """`close` → `closing`, `run` → `running`, `open` → `opening`."""
    if word.endswith("e") and not word.endswith("ee"):
        return word[:-1] + "ing"
    short = len(word) in {3, 4} and word[-1] not in "aeiouwxy" and word[-2] in _VOWELS and word[-3] not in _VOWELS
    return word + word[-1] * short * (word != "open") + "ing"


def _french(word: str) -> Iterator[str]:
    yield word
    if len(word) > 4 and word.endswith("er"):
        stem = word[:-2]
        yield from (stem + end for end in ("e", "es", "ez", "ons"))
        if stem.endswith("g"):
            yield stem + "eons"
    elif len(word) > 4 and word.endswith("rir"):
        yield from (word[:-2] + end for end in ("e", "es", "ez", "ons"))


def bones(word: str) -> str:
    """What carries a Darija word. Everyone writes the short vowels differently, or not at all.

    `chouf`, `chof` and `chuf` are one word, and so are `liya` and `lia`: the long vowels are kept, each in one
    spelling. This is also where a word spelled out of Arabic letters meets the same word typed in Latin ones.
    """
    word = re.sub(r"(?<=.)e|(?<=[^\W\d_])'", "", word.replace("ea", "3").replace("x", "ch"))
    word = re.sub(r"ou|[ou]", "w", word.replace("q", "9").replace("sh", "ch")).replace("i", "y")
    return re.sub(r"(.)\1+", r"\1", word)


def skeleton(word: str) -> str:
    """Only the consonants: `kat3ref` and `كتعرف`, `derti` and `درتي`. Too little to tell short words apart."""
    kept = bones(word)
    return kept[:1] + re.sub(r"[awy2]", "", kept[1:])


def alike(said: str, listed: str) -> bool:
    """Whether a word of a sentence is the word of a list, written another way."""
    if said == listed or bones(said) == bones(listed):
        return True
    return len(skeleton(listed)) >= 3 and skeleton(said) == skeleton(listed)


_Exact = dict[str, list[tuple[_Phrase, Verb, Language]]]
# "Prepare" is English and French. Each phrase remembers every language it belongs to.
_SPOKEN_IN: dict[_Phrase, set[Language]] = {}


def _build() -> tuple[_Exact, _Exact, dict[str, list[tuple[_Phrase, Verb]]]]:
    exact: dict[str, dict[_Phrase, tuple[Verb, Language]]] = {}
    ongoing: dict[str, dict[_Phrase, tuple[Verb, Language]]] = {}
    darija: dict[str, dict[_Phrase, Verb]] = {}
    for verb, table in VERBS.items():
        for language, spoken in table.items():
            for phrase in spoken:
                first, *rest = keys(phrase)
                for form in _french(first) if language is Language.FRENCH else (first,):
                    exact.setdefault(form, {}).setdefault((form, *rest), (verb, language))
                    _SPOKEN_IN.setdefault((form, *rest), set()).add(language)
                if language is Language.ENGLISH:
                    ongoing.setdefault(_ongoing(first), {}).setdefault((_ongoing(first), *rest), (verb, language))
                if language is Language.DARIJA:
                    darija.setdefault(bones(first), {}).setdefault((first, *rest), verb)
    return (
        _longest_first(exact),
        _longest_first(ongoing),
        {bones: sorted(found.items(), key=lambda form: -len(form[0])) for bones, found in darija.items()},
    )


def _longest_first(forms: dict[str, dict[_Phrase, tuple[Verb, Language]]]) -> _Exact:
    return {
        first: sorted(((phrase, *meaning) for phrase, meaning in found.items()), key=lambda form: -len(form[0]))
        for first, found in forms.items()
    }


_EXACT, _ONGOING, _DARIJA = _build()
# "Would you mind opening Chrome" is an order. "The server is up and running" is not one to run it.
_BEFORE_ONGOING = frozenset({"mind", "about", "try", "trying", "start", "without", "not", "consider"})
# Words that English or French also uses. As Darija they need a digit or a neighbour that gives the language away.
_PLAIN = re.compile(r"^[a-z]+$")


def opening_at(plain: Sequence[str], index: int, darija: bool = False) -> Opening | None:
    """The verb phrase that begins at `index`, the longest one that fits."""
    if index >= len(plain):
        return None
    ongoing = _ONGOING.get(plain[index], ()) if index and plain[index - 1] in _BEFORE_ONGOING else ()
    for phrase, verb, language in (*_EXACT.get(plain[index], ()), *ongoing):
        if tuple(plain[index : index + len(phrase)]) == phrase:
            return Opening(verb, language, len(phrase))
    if darija or not _PLAIN.match(plain[index]):
        for phrase, verb in in_darija(plain[index]):
            rest = plain[index + 1 : index + len(phrase)]
            if len(rest) == len(phrase) - 1 and all(
                _follows(word, listed) for word, listed in zip(rest, phrase[1:], strict=True)
            ):
                return Opening(verb, Language.DARIJA, len(phrase), phrase)
    return None


def _follows(said: str, listed: str) -> bool:
    """The later words of a phrase: `3awed dimari` is `3awed demarri`, and `l-erreur` may come without its article."""
    if alike(said, listed) or alike(said, listed.removeprefix("l-")):
        return True
    # `3awed lansi`: again, and any way to say start.
    return any(verb is Verb.START for _, verb in in_darija(listed)) and any(
        verb is Verb.START for _, verb in in_darija(said)
    )


def begins_an_order(key: str) -> bool:
    return key in _EXACT


def stands_in_darija(word: str) -> bool:
    """Whether the word is a verb of the lists as it stands, however its vowels are written: `rj3ha` is `reje3ha`."""
    return len(kept := bones(word)) >= 2 and kept in _DARIJA


def languages_of(phrase: Sequence[str]) -> frozenset[Language]:
    return frozenset(_SPOKEN_IN.get(tuple(phrase), ()))


def in_darija(word: str) -> list[tuple[_Phrase, Verb]]:
    """Phrases whose first verb this could be a form of, without its person and its object."""
    # A word that is in the lists as it stands is that word: `reje3ha` is not `reje3` and what it is done to.
    if len(bones(word)) >= 2 and (whole := _DARIJA.get(bones(word))):
        return whole
    for before in _BEFORE:
        if not word.startswith(before):
            continue
        rest = word[len(before) :]
        for after in _AFTER:
            stem = rest[: len(rest) - len(after)] if after and rest.endswith(after) else rest if not after else ""
            if len(stem) >= 2 and (found := _DARIJA.get(bones(stem))) and len(bones(stem)) >= 2:
                return found
    return []
