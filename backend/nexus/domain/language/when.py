"""Times, durations and triggers: "every weekday at 9", "dans 20 minutes", "ila cpu fat 90%"."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from nexus.domain.language.text import Word, find_phrase, keys
from nexus.domain.language.types import Schedule, Threshold, Trigger

EVERY_DAY = (0, 1, 2, 3, 4, 5, 6)
WEEKDAYS = (0, 1, 2, 3, 4)
WEEKEND = (5, 6)

_DAYS: dict[str, tuple[int, ...]] = {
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


def unit_minutes(key: str) -> float | None:
    if key in _MINUTES:
        return 1.0
    if key in _HOURS:
        return 60.0
    if key in _SECONDS:
        return 1 / 60
    return None


def duration(tokens: Sequence[Word], start: int = 0) -> tuple[float, int, int] | None:
    """The first duration from `start`: minutes, and the span of words that said it."""
    for index in range(start, len(tokens)):
        amount = number(tokens[index])
        glued = re.match(r"^(\d+)(min|mn|h|s|sec)$", tokens[index].key)
        if glued:
            return float(glued.group(1)) * (unit_minutes(glued.group(2)) or 1 / 60), index, index + 1
        if amount is not None and index + 1 < len(tokens):
            minutes = unit_minutes(tokens[index + 1].key)
            if minutes is not None:
                return amount * minutes, index, index + 2
        if tokens[index].key in {"an", "une", "a"} and index + 1 < len(tokens):
            minutes = unit_minutes(tokens[index + 1].key)
            if minutes is not None:
                return minutes, index, index + 2
    return None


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
        named = [plain[after]] if after < len(plain) else []
        days = _DAYS.get(named[0]) if named else None
        if days is None:
            return None
        after += 1
        while after + 1 < len(plain) and plain[after] in {"and", "et", "w", ","} and plain[after + 1] in _DAYS:
            days = tuple(sorted({*days, *_DAYS[plain[after + 1]]}))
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
