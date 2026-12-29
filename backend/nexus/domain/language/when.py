"""Times, durations and triggers: "every weekday at 9", "dans 20 minutes", "ila cpu fat 90%"."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from nexus.domain.language.text import Word, find_phrase, keys
from nexus.domain.language.types import Schedule, Threshold, Trigger
from nexus.domain.language.verbs import bones

EVERY_DAY = (0, 1, 2, 3, 4, 5, 6)
WEEKDAYS = (0, 1, 2, 3, 4)
WEEKEND = (5, 6)

DAY_NAMES: dict[str, tuple[int, ...]] = {
    **dict.fromkeys(("day", "days", "jour", "jours", "nhar", "youm", "morning", "matin", "matins", "sba7"), EVERY_DAY),
    **dict.fromkeys(("weekday", "weekdays", "workday", "workdays"), WEEKDAYS),
    **dict.fromkeys(("weekend", "weekends", "week-end", "week-ends"), WEEKEND),
    **dict.fromkeys(("monday", "mondays", "lundi", "lundis", "tnin", "ltnin"), (0,)),
    **dict.fromkeys(("tuesday", "tuesdays", "mardi", "mardis", "tlat", "tlata"), (1,)),
    **dict.fromkeys(("wednesday", "wednesdays", "mercredi", "mercredis", "larb3", "l'arb3a", "larb3a"), (2,)),
    **dict.fromkeys(("thursday", "thursdays", "jeudi", "jeudis", "khmis", "lkhmis"), (3,)),
    **dict.fromkeys(("friday", "fridays", "vendredi", "vendredis", "jem3a", "jjem3a"), (4,)),
    **dict.fromkeys(("saturday", "saturdays", "samedi", "samedis", "sebt", "ssebt"), (5,)),
    **dict.fromkeys(("sunday", "sundays", "dimanche", "dimanches", "l7ed", "7ed"), (6,)),
}
_MORNING = frozenset({"morning", "matin", "matins", "sba7"})
_MINUTES = frozenset({"minute", "minutes", "min", "mins", "mn", "d9i9a", "d9ay9", "dqiqa", "dqayeq"})
_HOURS = frozenset({"hour", "hours", "hr", "hrs", "h", "heure", "heures", "sa3a", "swaye3", "swaya3"})
_SECONDS = frozenset({"s", "second", "seconds", "sec", "secs", "seconde", "secondes", "tanya", "twani"})
# Darija has a word for half of something, for a quarter of it, and for two of it.
_HALF = frozenset({"ness", "nes", "nos", "noss", "nss", "half", "demi", "demie"})
_QUARTER = frozenset({"rbe3", "rbo3", "rob3", "rb3", "reb3", "quarter", "quart"})
_PAIRS = {"sa3tayn": 120.0, "sa3tin": 120.0, "d9i9tayn": 2.0, "d9i9tin": 2.0}
_AND = frozenset({"w", "ou", "o", "wa", "et", "and"})
# `mn b3d sa3a`: after these, a unit alone is one of it.
_FROM_NOW = frozenset({"b3d", "be3d", "ba3d", "f", "fi", "in", "dans", "hna", "daba"})
_IN_SO_LONG = frozenset({"in", "dans", "within", "after", "apres", "pendant", "during", "for", "b3d", "hna", "daba"})
_AT_AN_HOUR = frozenset({"at", "a", "around", "vers", "m3a", "by"})
_ONE = frozenset({"a", "an", "un", "une"})
_THREE = frozenset({"three", "trois", "3", "tlata", "tlt"})
_QUARTERS = frozenset({"quarters", "quarts"})
_OF_ONE = frozenset({"of", "an", "a", "d", "de"})
_SPELLED = {"one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0, "five": 5.0, "deux": 2.0, "trois": 3.0}

_EVERY = tuple(
    keys(phrase)
    for phrase in (
        "every",
        "each",
        "tous les",
        "toutes les",
        "chaque",
        "kol",
        "koul",
        "on",
        "en semaine",
        "le week-end",
    )
)
_AT = frozenset({"at", "a", "around", "vers", "m3a", "f", "fi"})
_WHEN = frozenset({"when", "whenever", "if", "quand", "si", "des", "lorsque", "ila", "melli", "mnin"})
_METRICS: dict[str, tuple[str, ...]] = {
    "cpu": ("cpu", "processor", "processeur"),
    "memory": ("ram", "memory", "memoire"),
    "disk": ("disk", "disque", "storage", "stockage"),
    "battery": ("battery", "batterie", "batri"),
}
_BELOW = frozenset(
    {
        "below",
        "under",
        "drops",
        "falls",
        "less",
        "sous",
        "descend",
        "dessous",
        "moins",
        "nzlet",
        "nzel",
        "9ell",
        "ta7t",
    }
)

# Every word of the lists above, for the module that brings a word to the spelling of the lists.
VOCABULARY = (
    frozenset(DAY_NAMES)
    | (_MINUTES | _HOURS | _SECONDS | _AT | _WHEN | _BELOW)
    | (_HALF | _QUARTER | frozenset(_PAIRS))
    | frozenset(key for phrase in _EVERY for key in phrase)
    | frozenset(word for spoken in _METRICS.values() for word in spoken)
)

_CLOCK = re.compile(r"^(\d{1,2})(?:[:h](\d{2})?)?$")
_NUMBER = re.compile(r"^(\d+(?:[.,]\d+)?)%?$")


@dataclass(frozen=True, slots=True)
class Found:
    """A trigger and the words it used, so the rest of the sentence can be read as a command."""

    trigger: Trigger
    start: int
    end: int


def number(word: Word) -> float | None:
    match = _NUMBER.match(word.key)
    return float(match.group(1).replace(",", ".")) if match else None


# `d9aye9` and `d9ay9` are one word. A digit says it is Darija, and Darija is compared by what carries the word.
_UNITS = {
    bones(word): minutes
    for words, minutes in ((_MINUTES, 1.0), (_HOURS, 60.0), (_SECONDS, 1 / 60))
    for word in words
    if re.search(r"[379]", word)
}


def unit_minutes(key: str) -> float | None:
    if key in _MINUTES:
        return 1.0
    if key in _HOURS:
        return 60.0
    if key in _SECONDS:
        return 1 / 60
    return _UNITS.get(bones(key)) if re.search(r"[379]", key) else None


def duration(tokens: Sequence[Word], start: int = 0) -> tuple[float, int, int] | None:
    """The first duration from `start`: minutes, and the span of words that said it."""
    for index in range(start, len(tokens)):
        if found := _lasts(tokens, index, index > start):
            total, end, unit = found
            # “1 hour and 20 minutes”, « 1 h 30 », `sa3a w 10 d9ay9`.
            joined = end + (end < len(tokens) and tokens[end].key in _AND)
            following = _lasts(tokens, joined, False) if joined < len(tokens) else None
            if following and following[2] < unit:
                return total + following[0], index, following[1]
            if unit == 60.0 and end < len(tokens) and re.fullmatch(r"[0-5]\d", tokens[end].key):
                return total + int(tokens[end].key), index, end + 1
            return total, index, end
    return None


def _lasts(tokens: Sequence[Word], index: int, behind: bool) -> tuple[float, int, float] | None:
    """How many minutes the words from `index` on are, where they end, and the unit they were said in."""
    key = tokens[index].key
    before = tokens[index - 1].key if behind else ""
    hours = re.fullmatch(r"\d+h", key) or (
        key.isdigit() and tokens[index + 1 : index + 2] and tokens[index + 1].key in _HOURS
    )
    if hours and before in _AT_AN_HOUR:
        return None  # « à 23h », « à 23 heures »: that is when, and not for how long
    if glued := re.fullmatch(r"(\d+)(min|mn|h|s|sec)", key):
        unit = unit_minutes(glued[2]) or 1 / 60
        return float(glued[1]) * unit, index + 1, unit
    # “In 1h30” is how long it takes. “At 1h30” is an hour of the day.
    if (glued := re.fullmatch(r"(\d{1,2})h([0-5]\d)", key)) and before in _IN_SO_LONG:
        return int(glued[1]) * 60.0 + int(glued[2]), index + 1, 1.0
    if key in {"demi-heure", "demi-heures"}:
        return 30.0, index + 1, 60.0
    if said := spoken_span(tokens, index):
        return *_and_a_part(tokens, said[0], 60.0, index, said[1])[::2], 60.0
    if amount := _amount(tokens, index):
        many, at = amount
        if at < len(tokens) and tokens[at].key == "demi-heure":
            return many * 30.0, at + 1, 60.0
        if at < len(tokens) and (unit := unit_minutes(tokens[at].key) or 0.0):
            total, _, end = _and_a_part(tokens, many * unit, unit, index, at + 1)
            return total, end, unit
    # `mn b3d sa3a`, `mn hna sa3a`, `f d9i9a`: one of it, and maybe half of one more.
    if (unit := unit_minutes(key) or 0.0) and before in _FROM_NOW:
        total, _, end = _and_a_part(tokens, unit, unit, index, index + 1)
        return total, end, unit
    return None


def _amount(tokens: Sequence[Word], index: int) -> tuple[float, int] | None:
    """How many, and where the unit stands: “two and a half”, “half an”, “three quarters of an”, « un quart d' »."""

    def key(at: int) -> str:
        return tokens[at].key if at < len(tokens) else ""

    def over(at: int, words: frozenset[str]) -> int:
        while key(at) in words:
            at += 1
        return at

    first = key(index)
    if (first in _THREE and key(index + 1) in {"quarters", "quarts"}) or first in {"quarters", "quarts"}:
        return 0.75, over(index + 1, _QUARTERS | _OF_ONE)
    one = index + (first in _ONE)
    if key(one) in _HALF:
        return 0.5, over(one + 1, _OF_ONE)
    if key(one) in _QUARTER:
        return 0.25, over(one + 1, _OF_ONE)
    if first in _ONE:
        return (2.0, index + 3) if key(index + 1) == "couple" and key(index + 2) == "of" else (1.0, index + 1)
    many = number(tokens[index])
    many = _SPELLED.get(first) if many is None else many
    if many is None:
        return None
    half = index + 1 + (key(index + 1) in _AND)
    half += half > index + 1 and key(half) in _ONE
    return (many + 0.5, half + 1) if half > index + 1 and key(half) in _HALF else (many, index + 1)


def spoken_span(tokens: Sequence[Word], index: int) -> tuple[float, int] | None:
    """`ness sa3a`, `rbe3 sa3a`, `sa3tayn`: a duration Darija says without a number, and where it ends."""
    key = tokens[index].key
    if key in _PAIRS:
        return _PAIRS[key], index + 1
    part = 0.5 if key in _HALF else 0.25 if key in _QUARTER else None
    if part is None or index + 1 >= len(tokens):
        return None
    minutes = unit_minutes(tokens[index + 1].key)
    return (part * minutes, index + 2) if minutes is not None else None


def _and_a_part(tokens: Sequence[Word], total: float, unit: float, start: int, end: int) -> tuple[float, int, int]:
    """`sa3a w ness` is an hour and a half, and so are "an hour and a half" and « une heure et demie »."""
    if end + 1 < len(tokens) and tokens[end].key in _AND:
        part = end + 1 + (end + 2 < len(tokens) and tokens[end + 1].key in {"a", "un", "une"})
        if tokens[part].key in _HALF:
            return total + unit / 2, start, part + 1
        if tokens[part].key in _QUARTER:
            return total + unit / 4, start, part + 1
    # Arabic letters tie "and" to the next word: `ساعة ونص`.
    if end < len(tokens) and tokens[end].text in _TIED_PARTS:
        return total + unit * _TIED_PARTS[tokens[end].text], start, end + 1
    return total, start, end


_TIED_PARTS = {"ونص": 0.5, "ونصف": 0.5, "وربع": 0.25}


def clock(tokens: Sequence[Word], index: int) -> tuple[str, int] | None:
    """A time of day at `index`, as 24-hour `HH:MM`, and the position after it."""
    if index >= len(tokens):
        return None
    key = tokens[index].key
    if key in {"noon", "midi"}:
        return "12:00", index + 1
    if key in {"midnight", "minuit"}:
        return "00:00", index + 1
    glued = re.match(r"^(\d{1,2})(am|pm)$", key)
    match = glued or _CLOCK.match(key)
    if not match:
        return None
    hour = int(match.group(1))
    minute = 0 if glued else int(match.group(2) or 0)
    after = index + 1
    suffix = glued.group(2) if glued else (tokens[after].key if after < len(tokens) else "")
    if not glued and suffix in {"am", "pm"}:
        after += 1
    elif not glued and suffix in {"h", "heures", "heure", "o'clock"}:
        after += 1
        if after < len(tokens) and re.fullmatch(r"[0-5]\d", tokens[after].key):
            minute = int(tokens[after].key)
            after += 1
    if suffix == "pm" and hour < 12:
        hour += 12
    if suffix == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}", after


def find_trigger(tokens: Sequence[Word]) -> Found | None:
    return _schedule(tokens) or _threshold(tokens)


def _schedule(tokens: Sequence[Word]) -> Found | None:
    plain = [word.key for word in tokens]
    for opening in _EVERY:
        start = find_phrase(plain, opening)
        while start >= 0:
            found = _schedule_at(tokens, plain, start, start + len(opening), opening)
            if found:
                return found
            start = find_phrase(plain, opening, start + 1)
    return None


def _schedule_at(
    tokens: Sequence[Word], plain: list[str], start: int, after: int, opening: tuple[str, ...]
) -> Found | None:
    if opening == keys("en semaine"):
        days: tuple[int, ...] | None = WEEKDAYS
    elif opening == keys("le week-end"):
        days = WEEKEND
    else:
        # "every 15 minutes", "every hour": an interval has no time of day.
        if opening != ("on",):
            amount = number(tokens[after]) if after < len(tokens) else None
            unit = after + (amount is not None)
            scale = unit_minutes(plain[unit]) if unit < len(plain) else None
            if scale is not None:
                minutes = round((amount or 1) * scale)
                if 1 <= minutes <= 24 * 60:
                    return Found(Schedule(every_minutes=minutes), start, unit + 1)
            # `kol ness sa3a`, `kol sa3tayn`
            if after < len(tokens) and (said := spoken_span(tokens, after)) and 1 <= round(said[0]) <= 24 * 60:
                return Found(Schedule(every_minutes=round(said[0])), start, said[1])
        named = [plain[after]] if after < len(plain) else []
        days = DAY_NAMES.get(named[0]) if named else None
        if days is None or (opening == ("on",) and not named[0].endswith("s")):
            return None  # “on Friday” is the next one, and “on Fridays” are all of them
        after += 1
        while after + 1 < len(plain) and plain[after] in {"and", "et", "w", ","} and plain[after + 1] in DAY_NAMES:
            days = tuple(sorted({*days, *DAY_NAMES[plain[after + 1]]}))
            after += 2
    morning = any(key in _MORNING for key in plain[start:after])
    if after < len(plain) and plain[after] in _AT:
        moment = clock(tokens, after + 1)
        if moment:
            return Found(Schedule(days=days, at=(moment[0],)), start, moment[1])
    # The time may come first: "at 9 every weekday".
    if start >= 2:
        for back in (2, 3):
            if start - back >= 0 and plain[start - back] in _AT:
                moment = clock(tokens, start - back + 1)
                if moment and moment[1] == start:
                    return Found(Schedule(days=days, at=(moment[0],)), start - back, after)
    if opening == ("on",):
        return None
    return Found(Schedule(days=days, at=("09:00" if not morning else "08:00",)), start, after)


def _threshold(tokens: Sequence[Word]) -> Found | None:
    plain = [word.key for word in tokens]
    for start, key in enumerate(plain):
        if key not in _WHEN:
            continue
        window = plain[start + 1 : start + 6]
        metric = next(
            (name for name, spoken in _METRICS.items() if any(word in spoken for word in window)),
            None,
        )
        if metric is None:
            continue
        for index in range(start + 2, min(start + 14, len(tokens))):
            value = number(tokens[index])
            if value is None or not 0 <= value <= 100:
                continue
            end = index + 1
            if end < len(plain) and plain[end] in {"percent", "%", "pourcent", "pour"}:
                end += 1 + (plain[end] == "pour" and end + 1 < len(plain) and plain[end + 1] == "cent")
            below = any(word in _BELOW for word in plain[start:index])
            hold = 60
            if end < len(plain) and plain[end] in {"for", "pendant", "depuis", "moddat", "l"}:
                span = duration(tokens, end + 1)
                if span and span[1] == end + 1:
                    hold, end = round(span[0] * 60), span[2]
            return Found(
                Threshold(metric=metric, above=not below, value=value, hold_seconds=min(hold, 3600)),
                start,
                end,
            )
    return None
