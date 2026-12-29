"""What was worked out, in a sentence: “17% of 2350 is 399.5.”, “75 days. It is on Sunday 14 March 2027.”"""

from datetime import date, timedelta

from nexus.application.say import dates, say
from nexus.domain.language import sums
from nexus.domain.language.types import Goal, Language


def reckoned(goal: Goal, language: Language) -> str:
    """For a goal that the rules made out of the question, so its sum and its dates can be read."""
    about = goal.text or ""
    if goal.destination == "sum":
        told = sums.told(about, language)
        assert told is not None
        key = "reckon.sum" if told.exact else "reckon.sum.about"
        return say(key, language, asked=told.asked, result=told.result)
    first, second = (date.fromisoformat(day) for day in about.split("/"))
    match goal.destination:
        case "weekday":
            return say("reckon.weekday", language, date=dates(second if second != date.today() else first))
        case "years":
            years = second.year - first.year - (second.timetuple()[1:3] < first.timetuple()[1:3])
            return say("reckon.years", language, count=years)
        case "weeks":
            weeks, days = divmod(abs((second - first).days), 7)
            long = say("reckon.weeks.and" if days else "reckon.weeks", language, weeks=weeks, days=days)
        case _:
            days = abs((second - first).days)
            long = say("reckon.day" if days == 1 else "reckon.days", language, count=days)
    if first > second:
        return say("reckon.since", language, long=long, date=dates(second))
    if first in {(today := date.today()), today + timedelta(days=1)}:
        return (
            say("reckon.until", language, long=long, date=dates(second))
            if second != today
            else say("reckon.today", language)
        )
    return say("reckon.between", language, long=long, first=dates(first), second=dates(second))
