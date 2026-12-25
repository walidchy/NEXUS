"""Which of the three languages a sentence is in."""

import re
from collections.abc import Sequence

from nexus.domain.language import lexicon as lex
from nexus.domain.language.text import Word, find_phrase, words
from nexus.domain.language.types import Language
from nexus.domain.language.verbs import languages_of, opening_at

# Digits inside words (7ell, 3afak, d9i9a) are how Darija is typed in Latin letters.
_DIGIT_LETTER = re.compile(r"[a-z][379]|[379][a-z]")
_MEASURE = re.compile(r"^\d+(h|am|pm|min|mn|s|gb|mb|go|mo|x|p|k)\d*$")
_ACCENTS = re.compile("[àâçéèêëîïôùûœ]")
_CUES = tuple(entry for table in (lex.REPORT_CUES, lex.QUESTION_CUES) for entry in lex.phrases(table))


def _typed_as_darija(key: str) -> bool:
    return bool(_DIGIT_LETTER.search(key)) and not _MEASURE.match(key)


def speaks_darija(tokens: Sequence[Word]) -> bool:
    """Whether words such as `dir` or `sir` should be read as Darija."""
    plain = [word.key for word in tokens]
    known = sum(key in lex.HINTS[Language.DARIJA] for key in plain)
    return any(_typed_as_darija(key) and key not in lex.SPELLED_WITH_DIGITS for key in plain) or known >= 2


def language_of(text: str) -> Language:
    return language_in(words(text))


def language_in(tokens: Sequence[Word], fallback: Language = Language.ENGLISH) -> Language:
    """The language of the sentence: verbs count most, then the small words around them."""
    plain = [word.key for word in tokens]
    votes = dict.fromkeys(Language, 0.0)
    for language, hints in lex.HINTS.items():
        votes[language] += sum(1.0 for key in plain if key in hints)
    darija = speaks_darija(tokens)
    index = 0
    while index < len(plain):
        found = opening_at(plain, index, darija)
        if found:
            piece = plain[index : index + found.size]
            for language in languages_of(piece) or {found.language}:
                votes[language] += 2.0 if len("".join(piece)) > 3 else 1.0
        index += found.size if found else 1
    for phrase, language in _CUES:
        if find_phrase(plain, phrase) >= 0:
            votes[language] += 1.5
    # "prépare" and "prepare" fold to the same word. The accent tells them apart.
    votes[Language.FRENCH] += 2.0 * any(_ACCENTS.search(word.text.lower()) for word in tokens)
    votes[Language.DARIJA] += sum(2.0 for key in plain if _typed_as_darija(key) and key not in lex.SPELLED_WITH_DIGITS)
    best = max(votes.values())
    if best == 0:
        return fallback
    leaders = [language for language, count in votes.items() if count == best]
    return fallback if fallback in leaders else leaders[0]
