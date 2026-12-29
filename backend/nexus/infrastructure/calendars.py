"""A calendar that its owner can read under a secret address. Google, iCloud, Outlook and most others offer one.

It is a file with every event in it, which is fetched when somebody asks what is planned and never written to. The
events are given in the time of this computer.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import islice

from ical.calendar import Calendar
from ical.calendar_stream import IcsCalendarStream
from ical.compat import allow_partial_parse, enable_compat_mode
from ical.event import Event as Entry
from ical.exceptions import CalendarParseError

from nexus.domain.language.text import plain

# More than anybody has in the days that are asked about.
_MOST = 300


class CalendarError(Exception):
    """What was fetched is no calendar. The message is written for the user."""


@dataclass(frozen=True, slots=True, order=True)
class Event:
    begins: datetime
    ends: datetime
    title: str
    whole_day: bool = False
    place: str = ""


def parsed(text: str) -> tuple[Calendar, str]:
    """A calendar and the name it gives itself. An event that is written wrongly is left out, and the rest is read."""
    if "BEGIN:VCALENDAR" not in text[:2000]:
        raise CalendarError("There is no calendar behind this address.")
    try:
        with enable_compat_mode(text) as eased, allow_partial_parse():
            calendar = IcsCalendarStream.calendar_from_ics(eased)
    except (CalendarParseError, ValueError) as error:
        raise CalendarError("This calendar is written in a way that NEXUS cannot read.") from error
    named = re.search(r"^X-WR-CALNAME[^:\r\n]*:([^\r\n]+)", text, re.MULTILINE)
    return calendar, plain(named[1].replace("\\", "").strip()) if named else ""


def between(calendar: Calendar, first: date, last: date, mine: str = "") -> list[Event]:
    """What lies on these days, both of them included. `mine` is the user's address: what they declined is left out."""
    begins, ends = _midnight(first), _midnight(last + timedelta(days=1))
    # An event for a whole day has no hour, and the day it is on depends on where one is. So the search is wider than
    # the question, and the answer is measured on the clock of this computer.
    around = calendar.timeline_tz(begins.tzinfo).overlapping(begins - timedelta(days=1), ends + timedelta(days=1))
    found = [_event(entry) for entry in _going_ahead(islice(around, _MOST), mine.casefold())]
    return sorted(event for event in found if event.begins < ends and (event.ends > begins or event.begins >= begins))


def _going_ahead(entries: Iterable[Entry], mine: str) -> Iterable[Entry]:
    for entry in entries:
        declined = any(
            str(guest.uri).casefold().removeprefix("mailto:") == mine and (guest.status or "").upper() == "DECLINED"
            for guest in entry.attendees
        )
        if (entry.status or "").upper() != "CANCELLED" and not (mine and declined):
            yield entry


def _event(entry: Entry) -> Event:
    title, place = _line(entry.summary) or "—", _line(entry.location)
    if isinstance(entry.start, datetime) and isinstance(entry.end, datetime):
        return Event(entry.start.astimezone(), entry.end.astimezone(), title, False, place)
    return Event(_midnight(entry.start), _midnight(entry.end), title, True, place)


def _line(text: str | None) -> str:
    return " ".join(plain(text or "").split())


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time()).astimezone()
