"""What starts an automation, in words: "Every weekday at 09:00", « Chaque lundi à 09:00 », `Kol nhar f 09:00`."""

from pathlib import Path

from nexus.application.say import moments, say
from nexus.domain.language.types import Language, Schedule, Threshold
from nexus.domain.workflow import FileChange, Manual, Starter, the_once

_DAYS = {
    Language.ENGLISH: ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    Language.FRENCH: ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    Language.DARIJA: ("tnin", "tlat", "larb3", "lkhmis", "jem3a", "sebt", "l7ed"),
}


def told(starter: Starter, language: Language = Language.ENGLISH) -> str:
    if isinstance(starter, Schedule):
        return _schedule(starter, language)
    if isinstance(starter, Threshold):
        side = "above" if starter.above else "below"
        reading = say(f"when.{starter.metric}", language)
        return say(f"when.{side}", language, reading=reading, value=f"{starter.value:.0f}", hold=starter.hold_seconds)
    if isinstance(starter, FileChange):
        return say("when.file_change", language, pattern=starter.pattern, folder=Path(starter.folder).name)
    if isinstance(starter, Manual):
        return say("when.manual", language)
    return say(f"when.{starter.event}", language)


def _schedule(schedule: Schedule, language: Language) -> str:
    if once := the_once(schedule):
        when = moments(once)[language.value]
        return when[:1].upper() + when[1:]
    if schedule.every_minutes:
        hours, minutes = divmod(schedule.every_minutes, 60)
        if schedule.every_minutes == 60:
            return say("when.hour", language)
        if not minutes:
            return say("when.hours", language, count=hours)
        return say("when.minutes", language, count=schedule.every_minutes)
    at = ", ".join(schedule.at)
    if len(schedule.days) == 7:
        return say("when.every_day", language, at=at)
    if schedule.days == (0, 1, 2, 3, 4):
        return say("when.weekdays", language, at=at)
    return say("when.days", language, days=", ".join(_DAYS[language][day] for day in schedule.days), at=at)
