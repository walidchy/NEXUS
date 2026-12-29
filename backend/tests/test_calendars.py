"""Calendars as Google, Outlook and iCloud really write them: weekly things, moved ones, whole days, odd time zones."""

from datetime import UTC, date, datetime

import pytest

from nexus.infrastructure.calendars import CalendarError, between, parsed

# What is hard in the file that Google sends: folded and escaped lines, a weekly lesson with one day left out and one
# moved, a whole day, something that was called off, an invitation that was declined, and a line that makes no sense.
GOOGLE = """BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
CALSCALE:GREGORIAN
METHOD:PUBLISH
X-WR-CALNAME:walid@example.com
X-WR-TIMEZONE:Europe/Paris
BEGIN:VTIMEZONE
TZID:Europe/Paris
X-LIC-LOCATION:Europe/Paris
BEGIN:DAYLIGHT
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
TZNAME:GMT+2
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
TZNAME:GMT+1
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261005T130000
DTEND;TZID=Europe/Paris:20261005T143000
RRULE:FREQ=WEEKLY;UNTIL=20270201T225959Z;BYDAY=MO,TH
EXDATE;TZID=Europe/Paris:20261224T130000
DTSTAMP:20261228T200000Z
UID:lesson@google.com
STATUS:CONFIRMED
SUMMARY:Software architecture\\, lecture
LOCATION:ENSIAS\\, Amphi 2
DESCRIPTION:Bring the laptop.\\nA second line that is long enough to be fold
 ed over two lines by whoever wrote this file.
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261231T150000
DTEND;TZID=Europe/Paris:20261231T163000
DTSTAMP:20261228T200000Z
UID:lesson@google.com
RECURRENCE-ID;TZID=Europe/Paris:20261231T130000
SUMMARY:Software architecture\\, lecture (moved)
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270111
DTEND;VALUE=DATE:20270112
DTSTAMP:20261228T200000Z
UID:holiday@google.com
SUMMARY:Independence Manifesto Day
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261229T120000
DTEND;TZID=Europe/Paris:20261229T123000
DTSTAMP:20261228T200000Z
UID:gone@google.com
STATUS:CANCELLED
SUMMARY:A meeting that was called off
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261229T130000
DURATION:PT45M
DTSTAMP:20261228T200000Z
ORGANIZER;CN=Someone:mailto:someone@example.com
ATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;CN=walid@example.com;X-NUM-GUESTS=0:mailto:walid@example.com
UID:call@google.com
SUMMARY:Call about the internship
X-GOOGLE-CONFERENCE:https://meet.google.com/abc-defg-hij
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261229T140000
DTEND;TZID=Europe/Paris:20261229T150000
DTSTAMP:20261228T200000Z
ATTENDEE;PARTSTAT=DECLINED;CN=Walid:mailto:Walid@Example.com
UID:no@google.com
SUMMARY:What was declined
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Paris:20261229T250000
DTSTAMP:20261228T200000Z
UID:broken@google.com
SUMMARY:An hour that does not exist
END:VEVENT
END:VCALENDAR
"""
# Outlook names the zones its own way, and gives them rules that began in the year 1601.
OUTLOOK = """BEGIN:VCALENDAR
METHOD:PUBLISH
PRODID:Microsoft Exchange Server 2010
VERSION:2.0
X-WR-CALNAME:Calendar
BEGIN:VTIMEZONE
TZID:Romance Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
BEGIN:VEVENT
DESCRIPTION:\\n
RRULE:FREQ=WEEKLY;UNTIL=20270630T080000Z;INTERVAL=1;BYDAY=TU;WKST=MO
UID:040000008200E00074C5B7101A82E00800000000
SUMMARY:Weekly meeting
DTSTART;TZID=Romance Standard Time:20261006T133000
DTEND;TZID=Romance Standard Time:20261006T140000
CLASS:PUBLIC
DTSTAMP:20261228T200000Z
LOCATION:Microsoft Teams Meeting
X-MICROSOFT-CDO-ALLDAYEVENT:FALSE
END:VEVENT
END:VCALENDAR
"""


def found(text: str, first: str, last: str = "", mine: str = "") -> list[tuple[str, str]]:
    calendar, _ = parsed(text.replace("\n", "\r\n"))
    events = between(calendar, date.fromisoformat(first), date.fromisoformat(last or first), mine)
    return [("all day" if one.whole_day else f"{one.begins.astimezone(UTC):%H:%M}", one.title) for one in events]


LESSON = "Software architecture, lecture"


def test_a_weekly_lesson_is_there_every_week_but_when_it_is_left_out_or_moved() -> None:
    assert found(GOOGLE, "2026-12-28") == [("12:00", LESSON)]
    assert found(GOOGLE, "2026-10-08") == [("11:00", LESSON)], "the same hour in Paris, before the clocks change"
    assert found(GOOGLE, "2026-12-24") == []
    assert ("14:00", f"{LESSON} (moved)") in found(GOOGLE, "2026-12-31")
    assert LESSON not in [title for _, title in found(GOOGLE, "2026-12-31")]
    assert found(GOOGLE, "2027-02-08") == [], "it has ended by then"


def test_the_place_and_the_name_of_the_calendar_are_read() -> None:
    calendar, name = parsed(GOOGLE)
    assert name == "walid@example.com"
    [event] = between(calendar, date(2026, 12, 28), date(2026, 12, 28))
    assert event.place == "ENSIAS, Amphi 2"


def test_a_whole_day_is_one_day() -> None:
    assert found(GOOGLE, "2027-01-10") == []
    assert found(GOOGLE, "2027-01-11")[0] == ("all day", "Independence Manifesto Day")
    assert found(GOOGLE, "2027-01-12") == []


def test_an_evening_that_goes_over_midnight_is_on_both_days() -> None:
    head = GOOGLE.partition("X-WR-TIMEZONE")[0]
    event = "UID:e\nDTSTAMP:20261228T200000Z\nSUMMARY:Friends\nDTSTART:20261230T220000\nDTEND:20261231T013000\n"
    calendar, _ = parsed(f"{head}BEGIN:VEVENT\n{event}END:VEVENT\nEND:VCALENDAR\n")
    on = [day for day in range(28, 32) if between(calendar, date(2026, 12, day), date(2026, 12, day))]
    assert on == [30, 31]
    [evening] = between(calendar, date(2026, 12, 30), date(2026, 12, 30))
    assert evening.begins == datetime(2026, 12, 30, 22).astimezone(), "without a zone, it is at that hour here"


def test_what_was_called_off_or_declined_is_not_planned() -> None:
    # What is at an hour that no day has is at least shown on its day.
    broken = ("all day", "An hour that does not exist")
    assert found(GOOGLE, "2026-12-29", mine="walid@example.com") == [broken, ("12:00", "Call about the internship")]
    assert ("13:00", "What was declined") in found(GOOGLE, "2026-12-29"), "nobody said whose calendar it is"


def test_the_zones_of_outlook_are_understood() -> None:
    assert found(OUTLOOK, "2026-12-29") == [("12:30", "Weekly meeting")]
    assert found(OUTLOOK, "2026-10-13") == [("11:30", "Weekly meeting")]


def test_days_come_in_their_order() -> None:
    week = found(GOOGLE, "2026-12-28", "2027-01-03", "walid@example.com")
    assert [title for _, title in week] == [
        LESSON,
        "An hour that does not exist",
        "Call about the internship",
        f"{LESSON} (moved)",
    ]


@pytest.mark.parametrize("text", ["", "<html>Sign in</html>", "BEGIN:VCARD\r\nEND:VCARD"])
def test_what_is_no_calendar_is_said(text: str) -> None:
    with pytest.raises(CalendarError, match="no calendar behind this address"):
        parsed(text)
