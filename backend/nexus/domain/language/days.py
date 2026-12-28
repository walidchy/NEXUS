"""How many days lie between two dates, counted and not guessed.

Asked how many days it is until the first of June, a small model says 48 as readily as 155. It reads a date well and
cannot count, so the count is made here and handed to it with the question.
"""

import re
import unicodedata
from datetime import date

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
_MONTH = rf"(?P<month>{'|'.join(sorted(_MONTHS, key=len, reverse=True))})\b\.?"
_DAY = r"(?P<day>\d{1,2}|first|premier|lowel|louwel)(?:st|nd|rd|th|er|e)?"
_YEAR = r"(?:,? (?P<year>(?:19|20)\d{2}))?\b"
_DATES = re.compile(
    rf"\b(?:(?P<y>(?:19|20)\d{{2}})-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}})|(?P<d2>\d{{1,2}})[/.](?P<m2>\d{{1,2}})[/.](?P<y2>(?:19|20)\d{{2}})"
    rf"|{_DAY} (?:of |de |d'|d |dyal )?{_MONTH}{_YEAR}"
    rf"|{_MONTH.replace('month', 'month2')} (?:the )?{_DAY.replace('day', 'day2')}{_YEAR.replace('year', 'year2')}"
    r"|(?P<feast>christmas|noel|new year|nouvel an|jour de l'an|ras l3am))"
)
_FEASTS = {"christmas": (12, 25), "noel": (12, 25)}
_ASKS = re.compile(
    r"\bhow (?:many (?:days|weeks|months)|long|old)\b|\bcombien de (?:jours|semaines|mois|temps)\b|\bquel age\b"
    r"|\bch[7h]al (?:mn |dyal |d )?(?:nhar|nharat|youm|yom|iyam|simana|simanat|lwe9t|l3mer|3omri|f 3omri)\b|\bch[7h]al b9a\b"
    r"|\b(?:what|which) (?:day|weekday)\b|\bquel jour\b|\b(?:ach|chno|ina) (?:mn )?nhar\b"
)
_IN_DAYS = re.compile(r"\b(?:days?|weeks?|jours?|semaines?|nhar|nharat|youm|yom|iyam|simana|simanat)\b")
_BACK = re.compile(
    r"\bsince\b|\bago\b|\bborn\b|\bold\b|\bdepuis\b|\bil y a\b|\bne le\b|\bnee le\b|\bage\b|\bmn dak\b|\btzadit\b|\btzadt\b"
)


def counted(asked: str, today: date) -> str:
    """What the question needs to be answered, or nothing when it asks for no count or names no date."""
    said = "".join(sign for sign in unicodedata.normalize("NFKD", asked.casefold()) if not unicodedata.combining(sign))
    said = said.replace("’", "'")
    if not _ASKS.search(said):
        return ""
    found = [when for match in _DATES.finditer(said) if (when := _read(match))]
    if not found:
        return ""
    back = bool(_BACK.search(said))
    first = _on(found[0], today, back and len(found) == 1)
    if len(found) > 1:
        begins, ends = first, _on(found[1], first or today, False)
    else:
        begins, ends = today, first
    if begins is None or ends is None:
        return ""
    begins, ends = sorted((begins, ends))
    days = (ends - begins).days
    weeks = f", which is {days // 7} weeks and {days % 7} days" if days >= 14 else ""
    # Asked for the days, it gave the years that stood beside them.
    years = 0 if _IN_DAYS.search(said) else ends.year - begins.year - (ends.timetuple()[1:3] < begins.timetuple()[1:3])
    return (
        f"(NEXUS has counted: from {_said(begins)} to {_said(ends)} it is {days} days{weeks}"
        f"{f', or {years} full years' if years else ''}.)"
    )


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
