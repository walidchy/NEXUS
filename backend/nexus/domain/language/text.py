"""Words with their original position, and one folded spelling to compare them by."""

import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from nexus.domain.language import arabic

# A letter, or one of the marks Arabic writes above and below its letters: `قلّب` is one word, not two.
_LETTER = rf"(?:[^\W_]|[{arabic.MARKS}])"
# A path, an address, a number with a unit or a plain word. The order matters: the longest
# reading comes first so `C:\\Users\\me` and `http://localhost:8000` stay whole.
_TOKEN = re.compile(
    rf"""
    https?://[^\s"'<>]+
    | [A-Za-z]:\\[^\s"'<>|]*
    | (?:~|\.{{1,2}})?/[^\s"'<>|]*[^\s"'<>|.,;!?]
    | ~
    | (?:[A-Za-z0-9-]+\.)+[a-z]{{2,}}(?:/[^\s"'<>|,;!?]*[^\s"'<>|.,;!?])?(?![^\W_])
    | \d+(?:[.,:h]\d+)*%?(?![^\W_])
    | {_LETTER}+(?:[._+\-]{_LETTER}+)*[+#]*
    | [,;:!?.،؛؟]
    """,
    re.VERBOSE,
)
_QUOTED = re.compile(r"[\"“«]\s*([^\"”»]+?)\s*[\"”»]")


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    key: str
    start: int
    end: int

    @property
    def is_break(self) -> bool:
        return self.key in {",", ";", ".", ":", "!", "?"}


# Characters that turn the writing around, so that a name reads in another order than its letters have,
# and the ones that take no room at all. A joiner stays: Arabic writing and emoji are made with it.
_UNSEEN = dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200b\u2060\ufeff"))


def plain(text: str) -> str:
    """The same text with nothing unseen in it, so what is shown is what is there."""
    return "".join(char for char in text.translate(_UNSEEN) if char in "\n\t" or unicodedata.category(char) != "Cc")


def brief(text: str, most: int = 80) -> str:
    """The beginning of a long text, cut between two words, to be quoted back."""
    if len(text) <= most:
        return text
    cut = text[: most - 1]
    return (cut[: cut.rindex(" ")] if " " in cut[most // 2 :] else cut).rstrip(" ,;:") + "…"


_SENTENCE = re.compile(r"(?<=[.!?…؟])\s+")
# A full stop after one of these ends no sentence: “call Mr. Alaoui”, “p. ex. demain”, “1. Open the door”.
_ABBREVIATED = re.compile(
    r"(?i)(?:^|[\s(])(?:mr|mrs|ms|dr|st|vs|etc|no|nr|p|ex|m|mm|mme|mlle|e\.g|i\.e|env)\.$|^\d{1,3}\.$"
)
_MARKS = re.compile(r"(?m)^\s*(?:#{1,6}|[-*•])\s+|\*\*(?=\S)|(?<=\S)\*\*|`")


def aloud(text: str, sentences: int = 2) -> str:
    """The beginning of an answer, for the ear: its first sentences, on one line. A voice that goes on is not heard out."""
    return " ".join(sentences_of(unmarked(text))[:sentences])


# A first sentence this long is said from its first clause on: nobody waits in silence for its end.
_LONG, _CLAUSE = 90, 24
_COMMA = re.compile(r"(?<=[,;:،؛])\s+")


def complete(text: str, sentences: int = 2) -> str:
    """The part of an answer that will not change any more while the rest of it is still being written.

    `aloud` of the finished answer begins with it. A sentence counts once another has begun, so the last one is
    never in it.
    """
    found = sentences_of(unmarked(text))
    if len(found) == 1 and len(found[0]) > _LONG:
        cut = next((place.end() for place in _COMMA.finditer(found[0], _CLAUSE, len(found[0]) - _CLAUSE)), 0)
        return found[0][:cut].rstrip()
    return " ".join(found[:-1][:sentences])


def sentences_of(text: str) -> list[str]:
    """The sentences of a text, on one line each. “Mr. Alaoui” is not where one ends."""
    found: list[str] = []
    for piece in _SENTENCE.split(" ".join(text.split())):
        if found and _ABBREVIATED.search(found[-1]):
            found[-1] += f" {piece}"
        elif piece:
            found.append(piece)
    return found


def unmarked(text: str) -> str:
    """What a language model wrote, without the stars and strokes that stand for bold words, code and lists."""
    return _MARKS.sub("", text)


def fold(text: str) -> str:
    """Lower-case, strip accents and unify apostrophes. Folding twice changes nothing."""
    text = text.replace("’", "'").replace("ʼ", "'").replace("œ", "oe").replace("Œ", "oe")
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unicodedata.normalize("NFKC", plain).casefold()


def words(text: str) -> list[Word]:
    """Split a sentence. French elisions (`l'application`, `d'abord`) become two words."""
    # The straight apostrophe has the same width, so positions still point into `text`.
    source = text.replace("’", "'").replace("ʼ", "'")
    found: list[Word] = []
    for match in _TOKEN.finditer(source):
        word = match.group()
        if word in _ARABIC_BREAKS:
            found.append(Word(word, _ARABIC_BREAKS[word], match.start(), match.end()))
        elif arabic.is_arabic(word):
            found += _in_arabic(word, match.start())
        else:
            found.append(Word(word, fold(word), match.start(), match.end()))
    return found


_ARABIC_BREAKS = {"،": ",", "؛": ";", "؟": "?"}


def _in_arabic(word: str, start: int) -> Iterator[Word]:
    """Darija in Arabic letters, under the Latin key the word lists use."""
    cut = arabic.tied(word)
    for text, begin in ((word[:cut], start), (word[cut:], start + cut)):
        if text and (key := arabic.latin(text)):
            yield Word(text, key, begin, begin + len(text))


def keys(text: str) -> tuple[str, ...]:
    """The folded words of a phrase, ready to compare against a sentence."""
    return tuple(word.key for word in words(text))


def find_phrase(haystack: Sequence[str], phrase: Sequence[str], start: int = 0) -> int:
    """The position of `phrase` inside `haystack`, or -1."""
    size = len(phrase)
    if not size:
        return -1
    for index in range(start, len(haystack) - size + 1):
        if tuple(haystack[index : index + size]) == tuple(phrase):
            return index
    return -1


def quoted(text: str) -> str | None:
    match = _QUOTED.search(text)
    return match.group(1).strip() if match else None


def original(text: str, span: Sequence[Word]) -> str:
    """The slice of the sentence that these words cover, with its own spelling."""
    if not span:
        return ""
    return text[span[0].start : span[-1].end].strip(" ,;.!?")


def asks_back(answer: str) -> bool:
    """Whether an answer of NEXUS ends with a question, so that what comes next is the answer to it."""
    return answer.rstrip(' ”»"*)').endswith(("?", "؟"))
