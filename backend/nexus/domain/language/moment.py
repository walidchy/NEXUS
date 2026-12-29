"""The moment that a sentence names: “tomorrow at half past eight”, « ce soir à 20h », « غدا مع الثامنة ونص ».

People leave out what is clear to them: which day it is, and whether it is morning or evening. An hour with neither is the
next one that comes. On another day one to six is in the afternoon, because whoever wants to be told something at four in
the morning says so.
"""

import re
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime, time, timedelta
from typing import NamedTuple

from nexus.domain.language import days, today
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.text import Word, keys
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.when import DAY_NAMES, duration, unit_minutes


class Moment(NamedTuple):
    at: datetime
    # The places of the words that say it. What is left of the sentence is what it is about.
    words: frozenset[int]
    # Whether an hour was named, and not only a day or a part of one. And whether a day was.
    exact: bool
    dated: bool = False


class _Hour(NamedTuple):
    start: int
    end: int
    hour: int
    minute: int
    # “15:30”, “08:30” and “noon” cannot be meant twelve hours later.
    sure: bool


class _Day(NamedTuple):
    start: int
    end: int
    day: date
    part: str = ""


class _Part(NamedTuple):
    start: int
    end: int
    part: str


def _set(words: str) -> frozenset[str]:
    return frozenset(keys(words))


_AT = _set("at by around about vers a m3a f fi 3la sa3a ssa3a l for pour") | {"@"}
# “In two hours”, « dans 2h »: that is how long it takes, and no hour of the day.
_FOR_SO_LONG = _set("in dans during pendant within after apres b3d mn men kol every each toutes tous les chaque")
_AM, _PM = frozenset({"am", "a.m"}), frozenset({"pm", "p.m"})
_CLOCK = re.compile(r"(\d{1,2})[:h](\d{2})(am|pm)?")
_GLUED = re.compile(r"(\d{1,2})(am|pm|h)")
_HOURS = _set("heure heures h")
_NOT_AN_HOUR = _set(
    "euros euro dh dirhams dollars percent pourcent % fois times km gb go mb mo eme places people files"
)
_LEADS_TO_SO_LONG = _set("in dans after apres mn men b3d mor daba hna mn")
_NAMED = {"noon": (12, 0), "midday": (12, 0), "midi": (12, 0), "midnight": (0, 0), "minuit": (0, 0)}
_COUNTED = dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"],
        range(1, 13),
        strict=True,
    )
)
_PARTS_OF_AN_HOUR = {
    keys(said): minutes
    for said, minutes in {
        **{
            "et demie": 30,
            "et demi": 30,
            "w ness": 30,
            "w nos": 30,
            "w noss": 30,
            "et quart": 15,
            "w rbe3": 15,
            "w rob3": 15,
        },
        **{"moins le quart": -15, "moins quart": -15, "9ell rbe3": -15, "9ell rob3": -15},
    }.items()
}

MORNING, AFTERNOON, EVENING, NIGHT = "morning", "afternoon", "evening", "night"
_PARTS = {
    keys(said): part
    for part, ways in {
        MORNING: "morning|matin|matinee|sba7|ssba7|lfjer|fjer|bekri",
        AFTERNOON: "afternoon|apres-midi|apres midi|mn b3d dohr|men b3d dohr|b3d dohr|mn b3d zwal|dohr",
        EVENING: "evening|soir|soiree|l3chiya|3chiya|l3chya|3chya",
        NIGHT: "tonight|night|nuit|lil|llil|yl",
    }.items()
    for said in ways.split("|")
}
# When only a part of the day is named.
_USUAL = {MORNING: 9, AFTERNOON: 15, EVENING: 19, NIGHT: 21, "": 9}
_THIS = _set("this ce cet cette had tonight")
_SMALL = _set("in the this du de l d dyal f fi le la les au aux ce cet cette had at on sur nhar next pour for a m3a mn")
_AFTER_A_DAY = _set("prochain prochaine next jay jaya ljay ljaya tali majy lmajy lmajya majya qui vient")
_AFTER_AN_HOUR = _set("pile sharp exactly precises tmam nishan nichan")
_WEEKDAYS = {name: which[0] for name, which in DAY_NAMES.items() if len(which) == 1} | {
    name: int(which) for name, which in today.WEEKDAYS.items()
}
_NEAR = {
    keys(said): away
    for said, away in {
        **{"the day after tomorrow": 2, "day after tomorrow": 2, "apres-demain": 2, "apres demain": 2, "b3d ghedda": 2},
        **{
            "mn b3d ghedda": 2,
            "men b3d ghedda": 2,
            "today": 0,
            "aujourd'hui": 0,
            "lyoum": 0,
            "lyouma": 0,
            "had nhar": 0,
        },
        **{"tomorrow": 1, "demain": 1, "ghedda": 1, "ghda": 1, "gheda": 1, "ghdda": 1, "a week from now": 7},
        **{"in a week": 7, "dans une semaine": 7, "mn b3d simana": 7, "tonight": 0},
    }.items()
}
_MANY_DAYS = {**dict.fromkeys(("day", "days", "jour", "jours", "iyam", "liyam", "ayam", "nhar", "youm"), 1)}
_MANY_DAYS |= dict.fromkeys(("week", "weeks", "semaine", "semaines", "simana", "simanat"), 7)
_IN = _set("in dans mn men daba hna b3d mor")
_WITH_DAYS = _set("d dyal")
# “Next week” is its Monday, as long as no day is named.
_NEXT_WEEK = {
    keys(said) for said in ("next week", "la semaine prochaine", "semaine prochaine", "simana jaya", "simana ljaya")
}


def moment_in(words: Sequence[Word], now: datetime, early: bool = False) -> Moment | None:
    """The first moment that is named, or nothing. `now` is where the user lives. `early` is for “wake me up at seven”."""
    said = [word.key for word in words]
    hour = next(_hours(said), None)
    named = list(_days(said, now.date()))
    day = min(named, key=lambda one: _apart(one, hour)) if named and hour else next(iter(named), None)
    part = next((one for one in _parts(said) if _belongs(one, hour, day, said)), None)
    if hour is None and day is None and part is None:
        return None
    about = part.part if part else day.part if day else MORNING if early else ""
    found = [one for one in (hour, day, part) if one is not None]
    at = _when(hour, day.day if day else None, about, now) if hour else _usually(day, about, now)
    words_of_it = frozenset(at for one in found for at in _with_small_words(said, one))
    return Moment(at, words_of_it, hour is not None, day is not None)


def moment_of(text: str, now: datetime) -> Moment | None:
    """The same for a sentence as it was written."""
    return moment_in(tokens_of(with_digits(text)).words, now)


def when_it_is_to_be(words: Sequence[Word], now: datetime) -> tuple[datetime, int, int] | None:
    """The time at one end of an order, “tomorrow at 8” or “in 20 minutes”, and the words from which to which it is.

    Midnight and noon by themselves are left out: they are as often a part of a name.
    """
    if span := duration(words):
        minutes, first, last = span
        while first and words[first - 1].key in _LEADS_TO_SO_LONG:
            first -= 1
        # “Set a timer of 5 minutes” is no order for later.
        if first == span[1] or words[first].key == "for":
            return None
        at = now + timedelta(minutes=minutes, seconds=59)
    else:
        moment = moment_in(words, now)
        if moment is None or not moment.exact:
            return None
        first, last = min(moment.words), max(moment.words) + 1
        named = [word.key for word in words[first:last]]
        if len(moment.words) != last - first or (
            len(named) < 3 and named[-1] in _NAMED and named[0] not in {"at", "a", "m3a"}
        ):
            return None
        at = moment.at
    return (at, first, last) if (first == 0) != (last == len(words)) else None


def _when(hour: _Hour, day: date | None, part: str, now: datetime) -> datetime:
    """The hour as it is meant, on that day or on the next one that has it."""
    clock, later = hour.hour, timedelta(0)
    either = not hour.sure and 1 <= clock <= 12 and not part
    if not hour.sure and part in {AFTERNOON, EVENING, NIGHT} and clock < 12 and not (part == NIGHT and clock < 5):
        clock += 12
    elif not hour.sure and part == NIGHT and clock <= 12:
        # “At one at night” and “at twelve at night” are after midnight, which is the night of the day that is named.
        clock, later = clock % 12, timedelta(days=1)
    elif not hour.sure and part == MORNING:
        clock %= 12
    elif either and day and day != now.date() and clock <= 6:
        clock += 12
    elif hour.sure and clock == 0 and day:
        later = timedelta(days=1)  # midnight of a day is its end
    base = day or now.date()
    first = _at(base, clock, hour.minute) + later
    if day and day != now.date():
        return first
    ways = [first, first + timedelta(hours=12)] if either and clock < 12 else [first]
    if either and clock <= 6 <= now.hour:
        ways = ways[1:]  # by day nobody means two in the night
    ways += [way + timedelta(days=1) for way in ways]
    return next((way for way in ways if way > now), ways[-1])


def _usually(day: _Day | None, part: str, now: datetime) -> datetime:
    """“Tomorrow morning”, “on Friday”, “tonight”: an hour that suits, and that is still to come."""
    at = _at(day.day if day else now.date(), _USUAL[part])
    if at > now:
        return at
    # “Tonight” at ten, or “today” in the afternoon: in an hour, as long as that is the same day.
    soon = (now + timedelta(hours=1)).replace(second=0, microsecond=0)
    return soon if day and soon.date() == now.date() else at + timedelta(days=1)


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute)).astimezone()


# -- the words --------------------------------------------------------------------------------


def _hours(said: list[str]) -> Iterator[_Hour]:
    index = 0
    while index < len(said):
        if found := _hour(said, index):
            yield found
            index = found.end
        else:
            index += 1


def _hour(said: list[str], index: int) -> _Hour | None:
    key, before = said[index], said[index - 1] if index else ""
    after = said[index + 1] if index + 1 < len(said) else ""
    if key in _NAMED:
        return _Hour(index, index + 1, *_NAMED[key], True)
    if key in {"half", "quarter"} and after in {"past", "to"} and index + 2 < len(said):
        whole = _number(said[index + 2])
        minutes = 30 if key == "half" else 15
        start = index - (before == "a")
        return _made(start, index + 3, whole, minutes if after == "past" else -minutes) if whole else None
    if match := _CLOCK.fullmatch(key):
        half = match[3] or (after if after in _AM | _PM else "")
        end = index + 1 + (not match[3] and bool(half))
        return _made(index, end, int(match[1]), int(match[2]), half, sure=match[1].startswith("0"))
    if match := _GLUED.fullmatch(key):
        if match[2] == "h" and before in _FOR_SO_LONG:
            return None
        return _with_its_part(said, index, index + 1, int(match[1]), match[2].replace("h", ""))
    whole = _number(key)
    if whole is None:
        return None
    if after in _AM | _PM:
        return _made(index, index + 2, whole, 0, after)
    if after == "o'clock" or said[index + 1 : index + 3] == ["o", "clock"]:
        return _made(index, index + (2 if after == "o'clock" else 3), whole)
    if after in _HOURS and before not in _FOR_SO_LONG:
        if index + 2 < len(said) and re.fullmatch(r"[0-5]\d", said[index + 2]):
            return _made(index, index + 3, whole, int(said[index + 2]))
        return _with_its_part(said, index, index + 2, whole)
    if (
        before in _AT
        and key.isdigit()
        and unit_minutes(after) is None
        and after not in _NOT_AN_HOUR | _MANY_DAYS.keys()
    ):
        return _with_its_part(said, index, index + 1, whole)
    return None


def _number(key: str) -> int | None:
    return int(key) if key.isdigit() and len(key) <= 2 else _COUNTED.get(key)


def _with_its_part(said: list[str], start: int, end: int, whole: int, half: str = "") -> _Hour | None:
    """« 8 heures et demie », `m3a 8 w ness`."""
    for phrase, minutes in _PARTS_OF_AN_HOUR.items():
        if tuple(said[end : end + len(phrase)]) == phrase:
            return _made(start, end + len(phrase), whole, minutes, half)
    return _made(start, end, whole, 0, half)


def _made(start: int, end: int, whole: int, minutes: int = 0, half: str = "", sure: bool = False) -> _Hour | None:
    whole, minutes = whole + minutes // 60, minutes % 60
    if whole > 23 or whole < 0:
        return None
    if half in _PM and whole < 12:
        whole += 12
    elif half in _AM and whole == 12:
        whole = 0
    return _Hour(start, end, whole, minutes, sure or bool(half) or whole > 12 or whole == 0)


def _days(said: list[str], now: date) -> Iterator[_Day]:
    index = 0
    while index < len(said):
        if found := _named_day(said, index, now):
            yield found
            index = found.end
        else:
            index += 1


def _named_day(said: list[str], index: int, now: date) -> _Day | None:
    for phrase, away in _NEAR.items():
        if tuple(said[index : index + len(phrase)]) == phrase:
            part = NIGHT if phrase == ("tonight",) else ""
            return _Day(index, index + len(phrase), now + timedelta(days=away), part)
    if any(tuple(said[index : index + len(phrase)]) == phrase for phrase in _NEXT_WEEK):
        return _Day(index, index + 2 + (said[index] == "la"), now + timedelta(days=7 - now.weekday()))
    if (weekday := _WEEKDAYS.get(said[index])) is not None:
        end = index + 1
        while end < len(said) and said[end] in _AFTER_A_DAY:
            end += 1
        return _Day(index, end, now + timedelta(days=(weekday - now.weekday()) % 7 or 7))
    if index and said[index].isdigit() and said[index - 1] in _IN:
        at = index + 1 + (index + 1 < len(said) and said[index + 1] in _WITH_DAYS)
        if at < len(said) and said[at] in _MANY_DAYS:
            return _Day(index - 1, at + 1, now + timedelta(days=int(said[index]) * _MANY_DAYS[said[at]]))
    # “The 5th of January”, « le 5 janvier », “January 5th”.
    for size in (4, 3, 2):
        if day := days.dated(" ".join(said[index : index + size]), now):
            return _Day(index, index + size, day)
    return None


def _parts(said: list[str]) -> Iterator[_Part]:
    ordered = sorted(_PARTS.items(), key=lambda entry: -len(entry[0]))
    index = 0
    while index < len(said):
        for phrase, part in ordered:
            if tuple(said[index : index + len(phrase)]) == phrase:
                yield _Part(index, index + len(phrase), part)
                index += len(phrase) - 1
                break
        index += 1


def _belongs(part: _Part, hour: _Hour | None, day: _Day | None, said: list[str]) -> bool:
    """“At eight in the evening”, “tomorrow morning”, “this evening”: and not “at eight, buy the morning paper”."""

    def touches(one: _Hour | _Day | None) -> bool:
        if one is None:
            return False
        between = said[one.end : part.start] if one.end <= part.start else said[part.end : one.start]
        return all(word in _SMALL | _AT for word in between)

    if touches(hour) or touches(day):
        return True
    before = tuple(said[max(0, part.start - 2) : part.start])
    if said[part.start] == "tonight" or (before and before[-1] in _THIS):
        return True
    # “In the evening”, « dans la matinée », `f lil`: by itself, and not beside an hour that is said elsewhere.
    return hour is None and (
        before[-1:] in {("f",), ("fi",)} or before in {("in", "the"), ("dans", "la"), ("dans", "le")}
    )


def _apart(one: _Day, hour: _Hour) -> int:
    return max(one.start - hour.end, hour.start - one.end, 0)


def _with_small_words(said: list[str], one: _Hour | _Day | _Part) -> range:
    """“on Friday”, “at eight sharp”: the words that only lead to it, or end it."""
    leads: Callable[[str], bool] = (_AT if isinstance(one, _Hour) else _SMALL).__contains__
    start, end = one.start, one.end
    while start and leads(said[start - 1]):
        start -= 1
    while end < len(said) and said[end] in _AFTER_AN_HOUR:
        end += 1
    return range(start, end)
