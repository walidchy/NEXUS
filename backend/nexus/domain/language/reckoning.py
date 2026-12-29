"""What can be worked out from the sentence alone: a sum, or the days until a date. The rules answer it, at once and right."""

import re
from datetime import datetime
from typing import Literal, NamedTuple

from nexus.domain.language import days
from nexus.domain.language.moment import moment_in
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.sums import sum_in
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.types import Language

Unit = Literal["sum", "days", "weeks", "weekday", "years"]

_WEEKS = re.compile(r"\b(?:weeks|semaines|simana|simanat)\b|أسابيع|اسابيع|سيمانة|سيمانات")
_WHICH_DAY = re.compile(
    r"\b(?:what|which) (?:day|weekday)\b|\bquel jour\b|\b(?:ach|chno|ina) (?:mn )?nhar\b|(?:اش|أش|شنو|اشمن|أشمن) (?:من )?نهار"
)
_HOW_OLD = re.compile(r"\bhow old\b|\bquel age\b|\bquel âge\b|\bch7al (?:f )?3omr\w*|شحال (?:ف)?عمر")


class Reckoning(NamedTuple):
    """`about` holds the sum in signs, or the two dates between which the days are counted."""

    unit: Unit
    about: str


def read(text: str, language: Language, now: datetime, before: str = "") -> Reckoning | None:
    """`before` is the sum that was worked out just now, in signs."""
    if signs := sum_in(text, language, before):
        return Reckoning("sum", signs)
    today = now.date()
    said = text.casefold()
    count = days.count_in(text, today) if days.asks_only_that(text) else None
    if count is None and days.asks_until(text):
        # “How many days until Friday?”
        words = tokens_of(with_digits(text)).words
        moment = moment_in(words, now)
        left = " ".join(word.key for at, word in enumerate(words) if not (moment and at in moment.words))
        count = days.Count(today, moment.at.date()) if moment and moment.dated and days.is_around(left) else None
    if count is None:
        return None
    unit: Unit = "days"
    if _WHICH_DAY.search(said):
        unit = "weekday"
    elif _HOW_OLD.search(said) and count.years:
        unit = "years"
    elif _WEEKS.search(said):
        unit = "weeks"
    dates = (count.ends, count.begins) if count.ends == today and unit == "days" else (count.begins, count.ends)
    return Reckoning(unit, "/".join(f"{day:%Y-%m-%d}" for day in dates))
