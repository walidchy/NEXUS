"""The e-mails, the calendar and the weather, when the user asks for them.

What somebody writes in a message or in an invitation is a stranger's text: it is marked as such, so nothing in it can
ask for anything. A message is sent only after the user has seen all of it and said yes, whatever they chose otherwise.
"""

from datetime import date, datetime, time, timedelta
from typing import Any, ClassVar, Literal
from urllib.parse import urlencode

from pydantic import Field, field_validator

from nexus.application.day import NotConnected, Numbered
from nexus.application.say import dates, moments, say, spans
from nexus.domain.clock import now
from nexus.domain.language.glossary import meanings
from nexus.domain.language.text import brief, fold, keys
from nexus.domain.language.today import city, named_day
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.calendars import CalendarError, Event
from nexus.infrastructure.hosts import HostError
from nexus.infrastructure.mailbox import Letter, MailboxError, Wanted, is_address
from nexus.infrastructure.web import WebError
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

# How far back a message is still new, and how much of one a model reads at a time.
_NEW_DAYS, _TEXT = 7, 6000
# How much of what is found is said by itself. The rest is counted.
_SAID = 3
# How much of one e-mail is read aloud: about a minute.
_ALOUD = 1200
_STRANGERS = frozenset({"private", "outside"})
# How far ahead “the exam” is looked for.
_COMING_WEEKS = 60


def _today() -> date:
    return now().astimezone().date()


def missing(what: NotConnected) -> Outcome:
    """Nothing went wrong: something is still to be connected, or to be said. The user hears it in their language."""
    return Outcome(summary=str(what), facts=[Fact(key=what.said, values=dict(what.values))], told=str(what))


# -- e-mail -------------------------------------------------------------------------------------


class LookParams(Params):
    what: Literal["new", "today", "last", "all"] = "new"
    who: str = Field(default="", max_length=120)
    words: str = Field(default="", max_length=200)
    count: int = Field(default=8, ge=1, le=25)


class MailLook(Tool[LookParams]):
    name = "mail.look"
    risk = Risk.READ_ONLY
    summary = (
        "The user's e-mails: the unread ones (`what`: new), those of today, or the last ones. `who` is a name or an "
        "address, `words` is what they are about: with one of these it searches all of them, old ones too. Gives each a "
        "number, and its sender, its subject and its first words."
    )
    params = LookParams
    offered = True
    brings = _STRANGERS
    then = "Read one whole with mail_read and its number, before you say what it asks or answer it."
    limit: ClassVar[float] = 75.0

    def available(self, box: Toolbox) -> bool:
        return box.day.has_mail

    def title(self, params: LookParams, box: Toolbox, language: Language) -> str:
        return say("mail.look", language)

    def scope(self, params: LookParams, box: Toolbox) -> Scope:
        return Scope(key="mail:look", label=box.day.address or "Your mailbox")

    async def run(self, params: LookParams, box: Toolbox) -> Outcome:
        searching = bool(params.who.strip() or params.words.strip())
        what = "all" if searching and params.what == "new" else params.what
        since = {"new": _today() - timedelta(days=_NEW_DAYS), "today": _today()}.get(what)
        wanted = Wanted(what == "new", since, params.who.strip(), params.words.strip())
        try:
            count, found = await box.day.letters(wanted, 1 if what == "last" else params.count)
        except NotConnected as what_is_missing:
            return missing(what_is_missing)
        except MailboxError as error:
            raise ToolError(str(error)) from error
        mine = box.day.address.casefold()
        kind = "unread e-mails of the last 7 days" if what == "new" else "e-mails"
        head = f"{count} {kind}, the newest {len(found)} first:" if found else f"There are no {kind} like that."
        return Outcome(
            summary=f"{count} {'e-mail' if count == 1 else 'e-mails'}",
            facts=[mail_said(count, [entry.letter for entry in found], what, params.who.strip())],
            data={"count": count},
            told="\n".join([head, *(_listed(entry, mine) for entry in found)]),
        )


async def new_mail(box: Toolbox) -> tuple[int, list[Letter]]:
    """How many unread ones the last days brought, and the newest of them."""
    count, found = await box.day.letters(Wanted(True, _today() - timedelta(days=_NEW_DAYS)), _SAID)
    return count, [entry.letter for entry in found]


def mail_said(count: int, letters: list[Letter], what: str, who: str) -> Fact:
    """What was found, to be said: one of them with its first words, and of several who wrote and about what."""
    if not letters:
        return Fact(key="fact.mail.none_from", values={"who": who}) if who else Fact(key="fact.mail.none")
    first = letters[0]
    if who or what == "last" or count == 1:
        text = brief(" ".join(first.text.split()), 320)
        one = {"who": first.sender, "when": moments(first.at), "subject": first.subject or "—", "text": text}
        return Fact(key="fact.mail.new_one" if what == "new" else "fact.mail.last", values=one)
    several = {"count": count, "list": _in_a_row(letters), "more": _more(count - min(_SAID, len(letters)))}
    return Fact(key="fact.mail.today" if what in {"today", "all"} else "fact.mail.new", values=several)


def mail_in_short(count: int, letters: list[Letter]) -> Fact:
    """The same as a part of something longer: without the words of any of them."""
    if count == 1 and letters:
        return Fact(key="brief.mail_one", values={"list": _in_a_row(letters)})
    return mail_said(count, letters, "new", "")


def _in_a_row(letters: list[Letter]) -> str:
    return "; ".join(f"{letter.sender}, “{brief(letter.subject or '—', 90)}”" for letter in letters[:_SAID])


def _more(count: int) -> dict[str, str]:
    """“and 4 more”, or nothing."""
    if count <= 0:
        return {"en": "", "fr": "", "ary": ""}
    return {"en": f" And {count} more.", "fr": f" Et {count} de plus.", "ary": f" W {count} khrin."}


def _listed(entry: Numbered, mine: str) -> str:
    letter = entry.letter
    whose = f"To {', '.join(letter.to[:3])}" if letter.address.casefold() == mine else f"From {_person(letter)}"
    first = brief(" ".join(letter.text.split()), 200)
    return f"[{entry.number}] {whose}, {moments(letter.at)['en']}: “{letter.subject}”\n    {first}"


def _person(letter: Letter) -> str:
    return letter.sender if letter.sender == letter.address else f"{letter.sender} <{letter.address}>"


class ReadParams(Params):
    # Nothing has the number 0: it is what “the third one” is when there were two.
    number: int = Field(ge=0)
    # Where to go on in a long one: the number the last part ended with.
    start: int = Field(default=0, ge=0)


class MailRead(Tool[ReadParams]):
    name = "mail.read"
    risk = Risk.READ_ONLY
    summary = "Read one e-mail whole. `number` is the one mail_look gave it. It stays unread in the mailbox."
    params = ReadParams
    offered = True
    brings = _STRANGERS
    limit: ClassVar[float] = 75.0

    def available(self, box: Toolbox) -> bool:
        return box.day.has_mail

    def title(self, params: ReadParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: ReadParams, box: Toolbox) -> Scope:
        return Scope(key="mail:look", label=box.day.address or "Your mailbox")

    async def run(self, params: ReadParams, box: Toolbox) -> Outcome:
        if not params.number:
            told = "There is no such e-mail among those that were named last. Look for it with mail_look."
            return Outcome(summary="No such e-mail", facts=[Fact(key="fact.mail.which")], told=told)
        try:
            letter = await box.day.letter(params.number)
        except (NotConnected, MailboxError) as error:
            raise ToolError(str(error)) from error
        part = letter.text[params.start : params.start + _TEXT]
        end = params.start + len(part)
        rest = (
            f"\n[{len(letter.text) - end} more characters. Read on with start={end}.]" if end < len(letter.text) else ""
        )
        files = f"\nAttached: {', '.join(letter.files)}" if letter.files else ""
        said = brief(" ".join(letter.text.split()), _ALOUD)
        return Outcome(
            summary=f"From {letter.sender}: “{brief(letter.subject, 80)}”",
            facts=[Fact(key="fact.mail.read", values={"who": letter.sender, "text": said or "—"})],
            data={"characters": len(letter.text)},
            told=(
                f"From: {_person(letter)}\nTo: {', '.join(letter.to[:5])}\nDate: {moments(letter.at)['en']}\n"
                f"Subject: {letter.subject}{files}\n\n{part or '(it has no text)'}{rest}"
            ),
        )


class SendParams(Params):
    to: str = Field(max_length=254)
    subject: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=4000)
    answers: int = Field(default=0, ge=0)

    @field_validator("to")
    @classmethod
    def _an_address(cls, value: str) -> str:
        value = value.strip()
        if not is_address(value):
            raise ValueError(f"“{value}” is no e-mail address. Find it with mail_look, or ask the user for it")
        return value


class MailSend(Tool[SendParams]):
    name = "mail.send"
    risk = Risk.DESTRUCTIVE
    says_itself = True
    summary = (
        "Send an e-mail, without files, from the user's mailbox. They read it first and say yes. `to` is one address, or "
        "the name of somebody who wrote to them. `answers` is the number of the e-mail that it answers, if any. Write it "
        "the way the user would, in the language of whoever gets it, and sign it with the user's name."
    )
    params = SendParams
    offered = True
    sends = True
    limit: ClassVar[float] = 75.0

    def available(self, box: Toolbox) -> bool:
        return box.day.has_mail

    def title(self, params: SendParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, to=params.to)

    def scope(self, params: SendParams, box: Toolbox) -> Scope:
        return Scope(key=f"mail:send:{params.to.casefold()}", label=f"To {params.to}: “{params.subject}”")

    async def run(self, params: SendParams, box: Toolbox) -> Outcome:
        try:
            found = await box.day.send(params.to, params.subject, params.text, params.answers)
        except (NotConnected, MailboxError) as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"Sent to {params.to}",
            facts=[Fact(key="fact.mail.sent", values={"to": params.to})],
            data={"among_sent": found},
        )

    async def verify(self, params: SendParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        # The server has taken it by now. A copy that is not there yet is no reason to say that it was not sent.
        return [Evidence(ok=True, label="It is among your sent e-mails")] if outcome.data.get("among_sent") else []


# -- the calendar -------------------------------------------------------------------------------


class AgendaParams(Params):
    # “today”, “tomorrow”, “friday”, “week”, “weekend”, a date like 2026-12-31, or “next” for what comes first.
    day: str = Field(default="today", max_length=40)


class CalendarLook(Tool[AgendaParams]):
    name = "calendar.look"
    risk = Risk.READ_ONLY
    summary = (
        "What the user has planned, from their calendar, with their reminders. `day` is today, tomorrow, a weekday, week, "
        "weekend, a date like 2026-12-31, or next for the first thing that comes."
    )
    params = AgendaParams
    offered = True
    brings = _STRANGERS
    limit: ClassVar[float] = 60.0

    def available(self, box: Toolbox) -> bool:
        return box.day.has_calendar

    def title(self, params: AgendaParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: AgendaParams, box: Toolbox) -> Scope:
        return Scope(key="calendar:look", label="Your calendar")

    async def run(self, params: AgendaParams, box: Toolbox) -> Outcome:
        today, following = _today(), params.day.strip().casefold() == "next"
        named = (today, today + timedelta(days=14)) if following else named_day(params.day, today)
        if named is None:
            raise ToolError(f"“{params.day}” is no day. Give today, tomorrow, a weekday or a date like {today}.")
        first, last = named
        moment = now().astimezone()
        try:
            found = await planned(box, first, last)
        except NotConnected as what_is_missing:
            return missing(what_is_missing)
        # What is over already is no plan any more.
        ahead = still_ahead(found, moment)
        if following:
            ahead = [event for event in ahead if event.whole_day or event.begins > moment][:1]
        return Outcome(
            summary=f"{len(ahead)} planned",
            facts=[_next(ahead) if following else agenda(ahead, first, last, over=bool(found))],
            data={"count": len(ahead)},
            told=_told(ahead, first, last),
        )


async def planned(box: Toolbox, first: date, last: date) -> list[Event]:
    """What the calendars and the reminders hold for these days."""
    begins = datetime.combine(first, time()).astimezone()
    ends = datetime.combine(last + timedelta(days=1), time()).astimezone()
    due = [(datetime.fromisoformat(row["due_at"]).astimezone(), row["title"]) for row in box.reminders.upcoming()]
    reminders = [Event(at, at, title) for at, title in due if begins <= at < ends]
    if not box.day.has_calendar and reminders:
        return sorted(reminders)
    try:
        return sorted([*await box.day.events(first, last), *reminders])
    except (CalendarError, WebError) as error:
        raise ToolError(str(error)) from error


async def planned_as(name: str, day: str, box: Toolbox) -> Event | None:
    """What goes by this name in the calendar: the next one of the coming weeks, or the one on the day that was named.
    `l-imti7an` is the exam, and the only thing on a day that was named is meant by whatever name."""
    today = _today()
    first, last = (named_day(day, today) if day else None) or (today, today + timedelta(days=_COMING_WEEKS))
    moment = now()
    if not box.day.has_calendar:
        await box.day.events(first, last)  # it says where one is connected
    ahead = [event for event in await box.day.events(first, last) if not event.whole_day and event.begins > moment]
    said = {fold(word) for word in keys(name) if len(word) > 2}
    said |= {fold(word) for word in keys(meanings(name).replace(" = ", " ")) if len(word) > 3}
    called = [event for event in ahead if any(_alike(word, keys(event.title)) for word in said)]
    return next(iter(called), ahead[0] if day and len(ahead) == 1 else None)


def _alike(word: str, title: tuple[str, ...]) -> bool:
    """“Exam”, « examen » and “exams” are one word."""
    return any(word == other or (min(len(word), len(other)) >= 4 and word[:4] == other[:4]) for other in title)


def still_ahead(events: list[Event], moment: datetime) -> list[Event]:
    return [event for event in events if event.whole_day or event.ends > moment or event.begins >= moment]


def agenda(events: list[Event], first: date, last: date, over: bool = False) -> Fact:
    """The days and what is on them, to be said. `over` says that there was something, earlier on."""
    day = spans(first, last, _today())
    if not events:
        return Fact(key="fact.day.over" if over else "fact.day.nothing", values={"day": day})
    several = first != last
    said = [_entry(event, several) for event in events[: 2 * _SAID]]
    listed = {language: "; ".join(entry[language] for entry in said) for language in ("en", "fr", "ary")}
    values = {"day": {key: text[:1].upper() + text[1:] for key, text in day.items()}, "list": listed}
    return Fact(key="fact.day.some", values={**values, "more": _more(len(events) - len(said))})


def _next(events: list[Event]) -> Fact:
    if not events:
        return Fact(key="fact.day.no_next")
    event = events[0]
    when = spans(event.begins.date(), event.begins.date(), _today()) if event.whole_day else moments(event.begins)
    return Fact(key="fact.day.next", values={"title": event.title, "when": when, "place": _place(event)})


def _entry(event: Event, with_day: bool) -> dict[str, str]:
    """The title, the hour and the place, in each language."""
    at = f"{event.begins:%H:%M}"
    if with_day:
        when = (
            moments(event.begins) if not event.whole_day else spans(event.begins.date(), event.begins.date(), _today())
        )
    elif event.whole_day:
        when = {"en": "all day", "fr": "toute la journée", "ary": "nhar kaml"}
    else:
        when = {"en": f"at {at}", "fr": f"à {at}", "ary": f"m3a {at}"}
    return {language: f"“{event.title}” {text}{_place(event)}" for language, text in when.items()}


def _place(event: Event) -> str:
    # The address of an online meeting is for a click, and not for the ear.
    return f", {brief(event.place, 60)}" if event.place and "://" not in event.place else ""


def _told(events: list[Event], first: date, last: date) -> str:
    days = f"{dates(first)['en']}" + (f" to {dates(last)['en']}" if last != first else "")
    if not events:
        return f"{days}: nothing is planned."
    lines = [
        f"- {dates(event.begins)['en']}, "
        + ("all day" if event.whole_day else f"{event.begins:%H:%M} to {event.ends:%H:%M}")
        + f": {event.title}"
        + (f" ({event.place})" if event.place else "")
        for event in events[:60]
    ]
    return "\n".join([f"{days}:", *lines])


class AddParams(Params):
    title: str = Field(min_length=1, max_length=200)
    # A day the way calendar.look takes it, or a date like 2026-12-31.
    day: str = Field(max_length=40)
    # “15:00”. Empty is all day.
    at: str = Field(default="", pattern=r"^$|^([01]?\d|2[0-3]):[0-5]\d$")
    minutes: int = Field(default=60, ge=5, le=24 * 60)
    place: str = Field(default="", max_length=200)

    @field_validator("day")
    @classmethod
    def _a_day(cls, value: str) -> str:
        named = named_day(value, _today())
        if named is None or named[0] != named[1]:
            raise ValueError(f"“{value}” is no single day. Give tomorrow, a weekday or a date like 2026-12-31")
        return named[0].isoformat()


class CalendarAdd(Tool[AddParams]):
    name = "calendar.add"
    risk = Risk.LOW
    instant = True
    says_itself = True
    summary = (
        "Plan something: opens the page of Google Calendar with it filled in, and the user presses Save there. `day` is "
        "tomorrow, a weekday or a date like 2026-12-31, `at` is a time like 15:00, or empty for a whole day."
    )
    params = AddParams
    offered = True
    limit: ClassVar[float] = 30.0

    def title(self, params: AddParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, title=brief(params.title, 60))

    def scope(self, params: AddParams, box: Toolbox) -> Scope:
        return Scope(key="calendar:add", label=f"{params.title}, {params.day} {params.at}".strip())

    async def run(self, params: AddParams, box: Toolbox) -> Outcome:
        day = date.fromisoformat(params.day)
        if params.at:
            hour, minute = map(int, params.at.split(":"))
            begins = datetime.combine(day, time(hour, minute))
            days = f"{begins:%Y%m%dT%H%M%S}/{begins + timedelta(minutes=params.minutes):%Y%m%dT%H%M%S}"
        else:
            days = f"{day:%Y%m%d}/{day + timedelta(days=1):%Y%m%d}"
        filled = {"action": "TEMPLATE", "text": params.title, "dates": days}
        if params.place:
            filled["location"] = params.place
        try:
            await box.host.open_address(f"https://calendar.google.com/calendar/render?{urlencode(filled)}")
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary="The page is open, filled in",
            facts=[Fact(key="fact.day.added")],
            told=(
                "The page of Google Calendar is open with everything filled in. It is not in the calendar yet: tell the user "
                "to press Save there. What stood in the calendar before is still where it was."
            ),
        )


# -- the weather --------------------------------------------------------------------------------


class WeatherParams(Params):
    # A city. Empty is where the user lives.
    place: str = Field(default="", max_length=80)
    day: str = Field(default="today", max_length=40)


class WeatherLook(Tool[WeatherParams]):
    name = "weather.look"
    risk = Risk.READ_ONLY
    summary = (
        "The weather now and in the next six days. `place` is a city, empty for where the user lives. `day` is today, "
        "tomorrow, a weekday, weekend, week or a date like 2026-12-31."
    )
    params = WeatherParams
    offered = True
    sends = True
    limit: ClassVar[float] = 45.0

    def title(self, params: WeatherParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: WeatherParams, box: Toolbox) -> Scope:
        return Scope(key="weather", label=params.place.strip() or "The weather")

    async def run(self, params: WeatherParams, box: Toolbox) -> Outcome:
        today = _today()
        named = named_day(params.day, today)
        if named is None:
            raise ToolError(f"“{params.day}” is no day. Give today, tomorrow, a weekday or a date like {today}.")
        try:
            report = await box.day.report(city(params.place))
        except NotConnected as what_is_missing:
            return missing(what_is_missing)
        except WebError as error:
            raise ToolError(str(error)) from error
        chosen = [day for day in report.days if named[0] <= day.day <= named[1]]
        if not chosen:
            told = "The forecast reaches six days ahead, and no further."
            return Outcome(summary=told, facts=[Fact(key="fact.weather.too_far")], told=told)
        lines = [
            f"- {dates(day.day)['en']}: {_SKIES[day.sky][0]}, {day.low} to {day.high} °C"
            + (f", {day.rain}% chance of rain" if day.rain is not None else "")
            + f", wind up to {day.wind} km/h"
            for day in chosen
        ]
        here = (
            f"{report.place} now: {report.now.degrees} °C, feels like {report.now.feels}, {_SKIES[report.now.sky][0]}."
        )
        return Outcome(
            summary=f"{report.place}, {report.now.degrees} °C",
            facts=[weather_said(report, named[0], named[1])],
            data={"place": report.place, "source": "Open-Meteo.com"},
            told="\n".join([here, *lines, "Source: Open-Meteo.com"]),
        )


# In English, in French and in Darija.
_SKIES: dict[str, tuple[str, str, str]] = {
    "clear": ("clear sky", "ciel clair", "sma safya"),
    "partly": ("some clouds", "quelques nuages", "chwiya d s7ab"),
    "cloudy": ("cloudy", "nuageux", "mghiyma"),
    "fog": ("fog", "brouillard", "dbab"),
    "drizzle": ("drizzle", "bruine", "chta khfifa"),
    "rain": ("rain", "pluie", "chta"),
    "heavy_rain": ("heavy rain", "forte pluie", "chta bezzaf"),
    "snow": ("snow", "neige", "telj"),
    "showers": ("showers", "averses", "chta mera mera"),
    "storm": ("thunderstorms", "orages", "r3ed w chta"),
}


def weather_said(report: Any, first: date, last: date) -> Fact:
    """The weather in a sentence or two, for the ear."""
    chosen = [day for day in report.days if first <= day.day <= last]
    if len(chosen) > 1:
        said = [
            {
                language: f"{spans(day.day, day.day, _today())[language]}, {_SKIES[day.sky][at]}, {day.low}–{day.high}"
                for at, language in enumerate(("en", "fr", "ary"))
            }
            for day in chosen
        ]
        listed = {language: "; ".join(entry[language] for entry in said) for language in ("en", "fr", "ary")}
        return Fact(key="fact.weather.days", values={"place": report.place, "list": listed})
    day = chosen[0]
    sky = report.now.sky if first == _today() else day.sky
    values = {
        "place": report.place,
        "day": spans(first, first, _today()),
        "sky": dict(zip(("en", "fr", "ary"), _SKIES[sky], strict=True)),
        "degrees": report.now.degrees,
        "low": day.low,
        "high": day.high,
        "rain": _rain(day.rain),
    }
    return Fact(key="fact.weather.now" if first == _today() else "fact.weather.day", values=values)


def _rain(chance: int | None) -> dict[str, str]:
    if chance is None:
        return {"en": "", "fr": "", "ary": ""}
    if chance < 10:
        return {"en": " No rain expected.", "fr": " Pas de pluie prévue.", "ary": " Ma kaynach chta."}
    return {
        "en": f" {chance}% chance of rain.",
        "fr": f" {chance} % de risque de pluie.",
        "ary": f" {chance}% t9der ttih chta.",
    }
