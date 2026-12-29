"""How many days lie between two dates, counted and not guessed.

Asked how many days it is until the first of June, a small model says 48 as readily as 155. It reads a date well and
cannot count, so the count is made here. A question that asks for nothing else is answered with it, and with any other
it is handed to the model.
"""

import re
import unicodedata
from datetime import date
from typing import NamedTuple

from nexus.domain.language import arabic
from nexus.domain.language.text import keys

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january|jan|janvier|yanayer|yanayr",
            "february|feb|fevrier|fevr|fbrayer|febrayer|fbrayr",
            "march|mars",
            "april|apr|avril|abril|avr",
            "may|mai|may",
            "june|jun|juin|yunyu|younyou|yunyo",
            "july|jul|juillet|yulyuz|youlyouz|yulyoz",
            "august|aug|aout|ghocht|ghucht",
            "september|sept|sep|septembre|chotanbir|chutanbir",
            "october|oct|octobre|oktobr|october",
            "november|nov|novembre|nowanbir|nuwanbir",
            "december|dec|decembre|dojanbir|dujanbir",
        ),
        1,
    )
    for name in names.split("|")
}
# The way they are called in Morocco, and the way the rest of the Arab world calls them, as `keys` spells them.
_IN_ARABIC = {
    key: number
    for number, names in enumerate(
        (
            *("يناير", "فبراير", "مارس", "أبريل ابريل", "ماي مايو", "يونيو", "يوليوز يوليو", "غشت أغسطس اغسطس"),
            *("شتنبر سبتمبر", "أكتوبر اكتوبر", "نونبر نوفمبر", "دجنبر ديسمبر"),
        ),
        1,
    )
    for key in keys(names)
}
_MONTHS |= _IN_ARABIC
VOCABULARY = frozenset(_IN_ARABIC)
_MONTH = rf"(?P<month>{'|'.join(sorted(_MONTHS, key=len, reverse=True))})\b\.?"
_DAY = r"(?P<day>\d{1,2}|first|premier|lowel|louwel)(?:st|nd|rd|th|er|e)?"
_YEAR = r"(?:,? (?P<year>(?:19|20)\d{2}))?\b"
_DATES = re.compile(
    rf"\b(?:(?P<y>(?:19|20)\d{{2}})-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}})|(?P<d2>\d{{1,2}})[/.](?P<m2>\d{{1,2}})[/.](?P<y2>(?:19|20)\d{{2}})"
    rf"|{_DAY} (?:of |de |d'|d |dyal )?{_MONTH}{_YEAR}"
    rf"|{_MONTH.replace('month', 'month2')} (?:the )?{_DAY.replace('day', 'day2')}{_YEAR.replace('year', 'year2')}"
    r"|(?P<feast>christmas|noel|new year|nouvel an|jour de l'an|l?ras l?3am|l?3am jdid))"
)
_FEASTS = {"christmas": (12, 25), "noel": (12, 25)}
_WORDS = re.compile(r"[\u0621-\u0652\u0670-\u06d3]+")
_ASKS = re.compile(
    r"\bhow (?:many (?:days|weeks|months)|long|old)\b|\bcombien de (?:jours|semaines|mois|temps)\b|\bquel age\b"
    r"|\bch[7h]al (?:mn |dyal |d )?(?:nhar|nharat|youm|yom|iyam|simana|simanat|lwe9t|l3mer|3omri|f 3omri)\b"
    r"|\bch[7h]al (?:b9a|ba9i|b9at|ba9a)\b"
    r"|\b(?:what|which) (?:day|weekday)\b|\bquel jour\b|\b(?:ach|chno|ina) (?:mn )?nhar\b"
)
_IN_DAYS = re.compile(r"\b(?:days?|weeks?|jours?|semaines?|nhar|nharat|youm|yom|iyam|simana|simanat)\b")
_AHEAD = re.compile(r"\b(?:until|till|left|remain\w*|before|avant|jusqu\w*|reste\w*|b9a|ba9i|ba9a|b9at)\b")
# What may stand around the question and the date.
_AROUND = frozenset(
    keys(
        "until till to before between and from now left are is there it the my birthday born on i was in we have s be of a at"
        " day days week weeks since old am age please ok hey jarvis nexus"
        " avant entre et jusqu au l le la mon anniversaire je suis ne nee il reste t est ce que y dans d ici encore restent du"
        " de des depuis ans avons nous svp stp"
        " b9a ba9i ba9a b9at bin nhar mn 3id l3id miladi lmiladi milad 3idmiladi tzadit tzadt tzdadit 3omri f w liya lina bach"
        " nwslo 7ta dyal 3afak"
    )
)
_BACK = re.compile(
    r"\bsince\b|\bago\b|\bborn\b|\bold\b|\bdepuis\b|\bil y a\b|\bne le\b|\bnee le\b|\bage\b|\bmn dak\b|\btzadit\b|\btzadt\b"
)


class Count(NamedTuple):
    begins: date
    ends: date
    # Nothing when it was asked for in days or weeks.
    years: int = 0

    @property
    def days(self) -> int:
        return (self.ends - self.begins).days


def counted(asked: str, today: date) -> str:
    """What the question needs to be answered, or nothing when it asks for no count or names no date."""
    count = count_in(asked, today)
    if count is None:
        return ""
    days = count.days
    weeks = f", which is {days // 7} weeks and {days % 7} days" if days >= 14 else ""
    return (
        f"(NEXUS has counted: from {_said(count.begins)} to {_said(count.ends)} it is {days} days{weeks}"
        f"{f', or {count.years} full years' if count.years else ''}.)"
    )


def count_in(asked: str, today: date) -> Count | None:
    said = _in_latin(asked)
    if not _ASKS.search(said):
        return None
    found = [when for match in _DATES.finditer(said) if (when := _read(match))]
    if not found:
        return None
    # « Combien de jours avant mon anniversaire ? Je suis né le 14 mars »: born long ago, and asked about what comes.
    back = bool(_BACK.search(said)) and not _AHEAD.search(said)
    first = _on(found[0], today, back and len(found) == 1)
    if len(found) > 1:
        begins, ends = first, _on(found[1], first or today, False)
    else:
        begins, ends = today, first
    if begins is None or ends is None:
        return None
    begins, ends = sorted((begins, ends))
    # Asked for the days, it gave the years that stood beside them.
    years = 0 if _IN_DAYS.search(said) else ends.year - begins.year - (ends.timetuple()[1:3] < begins.timetuple()[1:3])
    return Count(begins, ends, years)


def asks_only_that(asked: str) -> bool:
    """Whether the number is the whole answer. “How many days are left before the exam on 15 January?” is about more."""
    return is_around(_DATES.sub(" ", _in_latin(asked)))


def asks_until(asked: str) -> bool:
    """“How many days until Friday?”, whatever the day is called."""
    said = _in_latin(asked)
    return bool(_ASKS.search(said) and _AHEAD.search(said))


def is_around(said: str) -> bool:
    """Whether these words only lead to a question about days."""
    return all(word in _AROUND for word in re.findall(r"[^\W_]+", _ASKS.sub(" ", said)))


def _in_latin(asked: str) -> str:
    said = _WORDS.sub(lambda word: " ".join(keys(word[0])), asked) if arabic.is_arabic(asked) else asked
    said = "".join(sign for sign in unicodedata.normalize("NFKD", said.casefold()) if not unicodedata.combining(sign))
    return said.replace("’", "'")


def dated(said: str, today: date) -> date | None:
    """The day that these words are, and nothing else: “5 january”, “january 5th”, “2026-12-31”."""
    match = _DATES.fullmatch(said)
    found = _read(match) if match and not match["feast"] else None
    return _on(found, today, False) if found else None


def _read(match: re.Match[str]) -> tuple[int | None, int, int] | None:
    """The year, if one was said, the month and the day."""
    said = match.groupdict()
    if feast := said["feast"]:
        return (None, *_FEASTS.get(feast, (1, 1)))
    if said["y"] or said["y2"]:
        return int(said["y"] or said["y2"]), int(said["m"] or said["m2"]), int(said["d"] or said["d2"])
    day, year = said["day"] or said["day2"], said["year"] or said["year2"]
    return int(year) if year else None, _MONTHS[said["month"] or said["month2"]], int(day) if day.isdigit() else 1


def _on(when: tuple[int | None, int, int], today: date, back: bool) -> date | None:
    """The day that is meant: without a year the next one, or the last one when somebody looks back."""
    year, month, day = when
    try:
        if year:
            return date(year, month, day)
        this = date(today.year, month, day)
        if back and this > today:
            return date(today.year - 1, month, day)
        if not back and this < today:
            return date(today.year + 1, month, day)
    except ValueError:  # the 31st of June, or the 29th of February of a year that has none
        return None
    return this


def _said(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"
