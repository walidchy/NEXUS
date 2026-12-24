"""Numbers said as words: "twenty minutes", "le port trois mille", "à neuf heures".

A number is rewritten only where one is expected. "Remember that chapter two is late" keeps its words.
"""

import re

from nexus.domain.language.text import fold

_UNITS = {
    **dict(
        zip(
            ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"],
            range(13),
            strict=True,
        )
    ),
    **dict(
        zip(
            ["thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"],
            range(13, 20),
            strict=True,
        )
    ),
    **dict(
        zip(
            ["un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze"],
            range(1, 13),
            strict=True,
        )
    ),
    **dict(zip(["treize", "quatorze", "quinze", "seize"], range(13, 17), strict=True)),
    "une": 1,
    "oh": 0,
}
_TENS = {
    **dict(
        zip(
            ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
            range(20, 100, 10),
            strict=True,
        )
    ),
    **dict(zip(["vingt", "trente", "quarante", "cinquante", "soixante"], range(20, 70, 10), strict=True)),
    "vingts": 20,
}
_SCALES = {"hundred": 100, "cent": 100, "cents": 100, "thousand": 1000, "mille": 1000}
_JOIN = {"and", "et"}
_NUMBERS = _UNITS.keys() | _TENS.keys() | _SCALES.keys()
_AFTER = re.compile(
    r"^[\s-]*(?:%|percent\b|per cent\b|pour cent\b|minutes?\b|mins?\b|mn\b|hours?\b|heures?\b|h\b|seconds?\b|secondes?\b"
    r"|days?\b|jours?\b|am\b|pm\b|o'clock\b|files?\b|fichiers?\b)",
    re.IGNORECASE,
)
_BEFORE = re.compile(r"(?i)\b(?:ports?|at|à|vers|around|heures?)\s+$")
_RUN = re.compile(r"[^\W\d_]+(?:[-\s]+[^\W\d_]+)*")
_WORD = re.compile(r"[^\W\d_]+")


def with_digits(text: str) -> str:
    """The same sentence with its counted words as digits."""
    out, last = [], 0
    for start, end, value in _found(text):
        out += [text[last:start], value]
        last = end
        if text[end : end + 1] == "-":  # "dix-minutes"
            out, last = [*out, " "], end + 1
    return "".join([*out, text[last:]])


def _found(text: str) -> list[tuple[int, int, str]]:
    found: list[tuple[int, int, str]] = []
    pieces = list(_WORD.finditer(text))
    index = 0
    while index < len(pieces):
        stop = index
        while stop < len(pieces) and _continues(text, pieces, index, stop):
            stop += 1
        while stop > index and fold(pieces[stop - 1].group()) in _JOIN:
            stop -= 1
        if stop == index:
            index += 1
            continue
        start, end = pieces[index].start(), pieces[stop - 1].end()
        after_port = re.search(r"(?i)\bports?\s+$", text[:start])
        if after_port or _BEFORE.search(text[:start]) or _AFTER.match(text[end:]):
            said = [fold(piece.group()) for piece in pieces[index:stop]]
            found.append((start, end, _as_port(said) if after_port else _as_time(said) or str(_value(said))))
        index = stop
    return found


def _continues(text: str, pieces: list[re.Match[str]], first: int, at: int) -> bool:
    key = fold(pieces[at].group())
    if at > first and not re.fullmatch(r"[\s-]+", text[pieces[at - 1].end() : pieces[at].start()]):
        return False
    return key in _NUMBERS or (at > first and key in _JOIN)


def _value(said: list[str]) -> int:
    total = current = 0
    for word in said:
        if word in _JOIN:
            continue
        if word in _SCALES:
            scale = _SCALES[word]
            if scale == 1000:
                total, current = (total + max(current, 1)) * 1000, 0
            else:
                current = max(current, 1) * 100
        elif word in {"vingt", "vingts"} and current % 100 == 4:
            current += 76  # quatre-vingts
        else:
            current += _TENS.get(word, _UNITS.get(word, 0))
    return total + current


def _as_time(said: list[str]) -> str | None:
    """`eight thirty` → `8:30`. An hour cannot be followed by tens in any other reading."""
    if len(said) in {2, 3} and 1 <= _UNITS.get(said[0], 0) <= 12 and said[1] in _TENS and said[1] != "vingt":
        minutes = _value(said[1:])
        return f"{_UNITS[said[0]]}:{minutes:02d}" if minutes < 60 else None
    return None


def _as_port(said: list[str]) -> str:
    """`fifty-four thirty-two` and `five four three two` are read figure by figure, not added up."""
    if any(word in _SCALES for word in said):
        return str(_value(said))
    figures, pending = "", 0
    for index, word in enumerate(said):
        if word in _JOIN or (
            word == "quatre" and said[index + 1 : index + 2] and said[index + 1] in {"vingt", "vingts"}
        ):
            continue
        tens = 80 if word in {"vingt", "vingts"} and index and said[index - 1] == "quatre" else _TENS.get(word)
        if tens:
            figures += str(pending) if pending else ""
            pending = tens
        elif pending and _UNITS[word] < (20 if pending >= 60 else 10):
            figures, pending = figures + str(pending + _UNITS[word]), 0
        else:
            figures += str(_UNITS[word])
    return figures + (str(pending) if pending else "")
