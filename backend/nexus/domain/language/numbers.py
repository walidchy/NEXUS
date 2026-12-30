"""Numbers said as words: "twenty minutes", "le port trois mille", "à neuf heures", "khamsa d9ay9".

A number is rewritten only where one is expected. "Remember that chapter two is late" keeps its words.
"""

import re
from collections.abc import Sequence

from nexus.domain.language import arabic
from nexus.domain.language.text import Word, fold, keys, words
from nexus.domain.language.verbs import bones
from nexus.domain.language.when import unit_minutes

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
_BEFORE = re.compile(
    r"(?i)\b(?:ports?|at|à|vers|around|heures?|(?:volume|sound|son|brightness|luminosité)\s+(?:to|sur|up to|down to))\s+$"
)
_RUN = re.compile(r"[^\W\d_]+(?:[-\s]+[^\W\d_]+)*")
_WORD = re.compile(r"[^\W\d_]+")
# `3echra` is a word, and has a figure in it.
_WORD_OF_A_NUMBER = re.compile(r"(?:\d(?=[^\W\d_]))?[^\W\d_][\w]*")


def with_digits(text: str) -> str:
    """The same sentence with its counted words as digits."""
    text = _in_darija(text)
    out, last = [], 0
    for start, end, value in _found(text):
        out += [text[last:start], value]
        last = end
        if text[end : end + 1] == "-":  # "dix-minutes"
            out, last = [*out, " "], end + 1
    return "".join([*out, text[last:]])


def counted_out(text: str) -> str:
    """Every number that is said in words as digits, for a sentence that is about numbers: “twelve times eight”."""
    out, last = [], 0
    for start, end, value in _runs(text):
        out += [text[last:start], str(value)]
        last = end
    return "".join([*out, text[last:]])


_BETWEEN_FIGURES = re.compile(r"(?<=\d)\s*(?:[:h]|heures?|hours?|o'clock)\s*(?=\d|\W|$)")


def in_figures(text: str) -> str:
    """A sentence as it is written and as it is heard, in one form: “12:44” is said “twelve forty four”, and « 12 h 44 »
    is said « douze heures quarante-quatre »."""
    said = re.sub(r"\s*\b(?:percent|per cent|pour cent|pourcent)\b", "%", fold(counted_out(text)))
    said = re.sub(r"(?<=\d)\s*(?:point|virgule|,)\s*(?=\d)", ".", said)
    return " ".join(_BETWEEN_FIGURES.sub(" ", said).split())


def _runs(text: str) -> list[tuple[int, int, int | str]]:
    found: list[tuple[int, int, int | str]] = []
    pieces = list(_WORD_OF_A_NUMBER.finditer(text))
    index = 0
    while index < len(pieces):
        stop = index
        while stop < len(pieces) and _continues(text, pieces, index, stop):
            stop += 1
        while stop > index and fold(pieces[stop - 1].group()) in _JOIN:
            stop -= 1
        if stop > index:
            said = [fold(piece.group()) for piece in pieces[index:stop]]
            found.append((pieces[index].start(), pieces[stop - 1].end(), _as_time(said) or _value(said)))
            index = stop
            continue
        count = _counts(pieces[index].group())
        end = index
        if count is not None and count < 20 and index + 2 < len(pieces):
            # `khamsa w 3echrin`: five and twenty.
            tens = _counts(pieces[index + 2].group())
            joined = next(iter(keys(pieces[index + 1].group())), "")
            if tens is not None and 20 <= tens < 100 and joined in _AND:
                count, end = count + tens, index + 2
        if count is not None:
            found.append((pieces[index].start(), pieces[end].end(), count))
        index = end + 1
    return found


def _counts(word: str) -> int | None:
    key = next(iter(keys(word)), "")
    return _COUNTS.get(key) or (_BY_BONES.get(bones(key)) if arabic.is_arabic(word) else None)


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


# -- Darija ---------------------------------------------------------------------------------------

# How Darija counts, in the spellings people type. In Arabic letters the same words are found by what carries them.
_COUNTS: dict[str, int] = {
    word: value
    for value, spellings in {
        1: "wa7ed wa7d wahed wahd we7da w7da",
        2: "jouj juj zouj zoj jooj",
        3: "tlata tleta telt tlt",
        4: "rb3a reb3a arb3a",
        5: "khamsa khemsa khmsa khams khems khms",
        6: "setta stta sett",
        7: "seb3a sb3a seb3 sb3",
        8: "tmanya tmenya tmnya tmania temn tmn",
        9: "tes3oud ts3oud tes3a ts3a tes3 ts3",
        10: "3echra 3chra 3achra 3echr 3chr",
        11: "7dach 7dech 7ddach",
        12: "tnach tnnach",
        13: "tlettach tltach teltach",
        14: "rbe3tach rb3tach rba3tach",
        15: "khmestach khmstach khamstach",
        16: "settach sttach",
        17: "sbe3tach sb3tach",
        18: "tmentach tmntach",
        19: "tse3tach ts3tach",
        20: "3echrin 3chrin 3achrin",
        30: "tlatin tlatine",
        40: "rb3in reb3in arb3in",
        50: "khamsin khemsin khmsin",
        60: "settin sttin",
        70: "seb3in sb3in",
        80: "tmanin tmanyin",
        90: "tes3in ts3in",
        100: "mya miya mia",
    }.items()
    for word in spellings.split()
}
_BY_BONES = {bones(word): value for word, value in _COUNTS.items()}
_OF = frozenset({"d", "dyal", "dial", "de"})
_AND = frozenset({"w", "ou", "o", "wa"})
_CLOCK = frozenset({"sa3a", "ssa3a"})
_AT = frozenset({"f", "fi", "m3a"}) | _CLOCK
# The hour the way it is written: « مع الثالثة ونص ». Elsewhere « الثالثة » is the third of something.
_HOURS = {"wa7da": 1, "tanya": 2, "talta": 3, "rab3a": 4, "khamsa": 5, "sadsa": 6, "sab3a": 7, "tamna": 8, "tas3a": 9}
_HOURS |= {"3achra": 10, "7adia": 11}
_AND_TEN = frozenset({"3chra", "3achra", "3chr"})
_HALF = frozenset({"ness", "nes", "nos", "noss", "nss"})
_QUARTER = frozenset({"rbe3", "rbo3", "rob3", "rb3", "reb3"})
_LESS = frozenset({"9ell", "ghir", "lla", "illa"})
_HUNDRED = frozenset({"mya", "lmya", "miya", "lmiya", "mia"})
# A day of the week or the hour: `f tlata` can be both, and only what follows can tell.
_ALSO_A_DAY = frozenset({"tlata", "tlat"})
_DIGIT = re.compile(r"[379]")


def _in_darija(text: str) -> str:
    """`khamsa d9ay9` → `5 d9ay9`, `عشرة ديال الدقايق` → `10 الدقايق`, `f tes3oud w ness` → `f 9:30`."""
    tokens = words(text)
    out: list[str] = []
    last = index = 0
    while index < len(tokens):
        counted = _counted(tokens, index)
        said = _expected(tokens, index, *counted) if counted else None
        if counted is None or said is None:
            index = counted[1] if counted else index + 1
            continue
        digits, end = said
        out += [text[last : tokens[index].start], digits]
        last = tokens[end - 1].end
        index = end
    return "".join([*out, text[last:]]) if out else text


def _count(word: Word) -> int | None:
    """What one word counts, if it is one of Darija's numbers."""
    if word.key in _COUNTS:
        return _COUNTS[word.key]
    if arabic.is_arabic(word.text) or _DIGIT.search(word.key):
        return _BY_BONES.get(bones(word.key))
    return None


def _counted(tokens: Sequence[Word], index: int) -> tuple[int, int] | None:
    """The number that begins at `index` and the position after it: `khamsa w 3echrin` is twenty-five."""
    value = _count(tokens[index])
    if index and tokens[index - 1].key in _AT and (hour := _HOURS.get(tokens[index].key)):
        eleven_or_twelve = index + 1 < len(tokens) and tokens[index + 1].key in _AND_TEN
        return ({11: 11, 2: 12}.get(hour, hour), index + 2) if eleven_or_twelve else (hour, index + 1)
    if value is None:
        return None
    joined = _and_then(tokens, index + 1)
    if value < 10 and joined:
        tens = _count(joined[0])
        if tens is not None and tens >= 20 and tens % 10 == 0 and tens < 100:
            return value + tens, joined[1]
    return value, index + 1


def _and_then(tokens: Sequence[Word], index: int) -> tuple[Word, int] | None:
    """The word after "and", and the position after it. Arabic letters tie the two: `وعشرين`, `ونص`."""
    if index + 1 < len(tokens) and tokens[index].key in _AND:
        return tokens[index + 1], index + 2
    if (
        index < len(tokens)
        and len(text := tokens[index].text) >= 3
        and text[0] == "و"
        and tokens[index].key not in _COUNTS
    ):
        word = tokens[index]
        return Word(text[1:], arabic.latin(text[1:]), word.start + 1, word.end), index + 1
    return None


def _expected(tokens: Sequence[Word], index: int, value: int, after: int) -> tuple[str, int] | None:
    """The digits to write and where they end, or nothing when the words do not count anything here."""
    unit = after + (after < len(tokens) and tokens[after].key in _OF)
    if unit < len(tokens) and unit_minutes(tokens[unit].key) is not None:
        # `khamsa d d9ay9`: the unit stays, and the small word between them goes.
        return str(value), unit
    if after + 1 < len(tokens) and tokens[after].key in {"f", "fi", "b"} and tokens[after + 1].key in _HUNDRED:
        return f"{value}%", after + 2
    if index and tokens[index - 1].key in _AT and tokens[index].key not in {"wa7ed", "wa7d", "wahed", "wahd"}:
        part = _part(tokens, after) if value <= 12 else None
        if part:
            minutes, end = part
            hour = value if minutes >= 0 else value - 1 or 12
            return f"{hour}:{minutes % 60:02d}", end
        a_day = tokens[index].key in _ALSO_A_DAY and tokens[index - 1].key not in _CLOCK
        return None if a_day else (str(value), after)
    return None


def _part(tokens: Sequence[Word], after: int) -> tuple[int, int] | None:
    """`w ness` is half past, `w rbe3` a quarter past, `9ell rbe3` a quarter to."""
    if joined := _and_then(tokens, after):
        part, end = joined
        minutes = 30 if part.key in _HALF else 15 if part.key in _QUARTER else None
        return (minutes, end) if minutes else None
    if after + 1 < len(tokens) and tokens[after].key in _LESS and tokens[after + 1].key in _QUARTER:
        return -15, after + 2
    return None
