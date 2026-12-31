"""What a day is made of: the e-mails, the calendar and the weather.

All three are looked at when somebody asks, and never in between: nothing here has a timer. The password of the mailbox
and the secret addresses of the calendars are in the keyring of the system. The settings hold only what may be shown.
"""

import asyncio
import re
import secrets as random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from ical.calendar import Calendar

from nexus.domain.language.sounds import bones
from nexus.domain.language.text import keys
from nexus.infrastructure import weather
from nexus.infrastructure.calendars import CalendarError, Event, between, parsed
from nexus.infrastructure.mailbox import Letter, Mailbox, MailboxError, Server, Wanted, server_of
from nexus.infrastructure.web import Web, WebError
from nexus.security.keychain import LOCKED
from nexus.security.secrets import SecretStore
from nexus.settings import SettingsStore

# A calendar of many years is a large file. It is fetched once for one answer, which may look into it several times.
_FEED_BYTES, _FEED_SECONDS = 25_000_000, 60.0
# And how long the dial goes on showing what was in it: longer than a morning, and not until the next day.
_STILL_TRUE = 6 * 3600.0
_WRITERS_SECONDS = 600.0
# How many e-mails are read out in a row to whoever says “read them”: as many as were named.
_MOST_ALOUD = 3
_MOST_CALENDARS = 6
# Where the user finds what the window asks for. The window names one of these, and never an address of its own.
PAGES = {
    "gmail": "https://myaccount.google.com/apppasswords",
    "icloud": "https://account.apple.com/",
    "yahoo": "https://login.yahoo.com/account/security",
    "google-calendar": "https://calendar.google.com/calendar/u/0/r/settings",
}
_PROBLEMS = (WebError, CalendarError)


class NotConnected(Exception):
    """What was asked for is not connected yet. The message says where it is done, and `said` is the same as a sentence
    for the user, in their language."""

    def __init__(self, message: str, said: str, **values: str) -> None:
        super().__init__(message)
        self.said, self.values = said, values


@dataclass(frozen=True, slots=True)
class Numbered:
    """A message and the number it goes by until NEXUS closes: short enough to be said, and to be repeated right."""

    number: int
    letter: Letter


class Day:
    def __init__(
        self,
        settings: SettingsStore,
        secrets: SecretStore,
        web: Web,
        mailbox: Callable[[Server, str, str], Mailbox] = Mailbox,
    ) -> None:
        self._settings, self._secrets, self._web, self._mailbox = settings, secrets, web, mailbox
        self._weather = weather.Weather(web)
        self._seen: dict[int, Letter] = {}
        self._numbers: dict[tuple[str, int], int] = {}
        # The numbers of what was named last, in that order: “the second one” is about those. And the one that was read
        # last, or that was the only one: “answer him” is about whoever wrote it.
        self._listed: list[int] = []
        self.at_hand = 0
        self._writers: tuple[float, list[tuple[str, str]]] = (0.0, [])
        self._feeds: dict[str, tuple[float, Calendar]] = {}

    def state(self) -> dict[str, Any]:
        """What is connected, for the page of settings. Nothing in it is secret."""
        chosen = self._settings.current.day
        return {
            "mail": {"address": chosen.mail, "ready": self.has_mail},
            "calendars": [{"id": one.id, "name": one.name} for one in chosen.calendars],
            "place": chosen.place.name,
        }

    # -- the mailbox --------------------------------------------------------------------------

    @property
    def address(self) -> str:
        return self._settings.current.day.mail

    @property
    def has_mail(self) -> bool:
        chosen = self._settings.current.day
        try:
            return bool(chosen.mail) and self._secrets.has(_mail_key(chosen.mail, chosen.mail_server))
        except MailboxError:
            return False

    async def connect_mail(self, address: str, password: str, server: str = "") -> int:
        """Try the address and its password, and keep them when they work. Returns how many are unread this week."""
        address, password, server = address.strip(), "".join(password.split()), server.strip()
        if not password:
            raise MailboxError("The password is missing.")
        unread = await asyncio.to_thread(self._mailbox(server_of(address, server), address, password).check)
        self.forget_mail()
        self._secrets.set(_mail_key(address, server), password)
        self._settings.update({"day": {"mail": address, "mail_server": server}})
        return unread

    def forget_mail(self) -> None:
        chosen = self._settings.current.day
        if chosen.mail:
            self._secrets.remove(_mail_key(chosen.mail, chosen.mail_server))
        self._seen.clear()
        self._numbers.clear()
        self._listed.clear()
        self.at_hand, self._writers = 0, (0.0, [])
        self._settings.update({"day": {"mail": "", "mail_server": ""}})

    def _box(self) -> Mailbox:
        chosen = self._settings.current.day
        name = _mail_key(chosen.mail, chosen.mail_server) if chosen.mail else ""
        password = self._secrets.get(name) if name else None
        if name and not password and self._secrets.locked(name):
            raise NotConnected(LOCKED.format(what="the key of your mailbox"), "fact.day.locked")
        if not password:
            message = "No mailbox is connected yet. It takes a minute, in Settings, under Your day."
            raise NotConnected(message, "fact.mail.connect")
        return self._mailbox(server_of(chosen.mail, chosen.mail_server), chosen.mail, password)

    async def letters(self, wanted: Wanted, most: int) -> tuple[int, list[Numbered]]:
        """How many there are, and the newest of them, each with its number."""
        count, numbered = await self._look(wanted, most)
        for address in await self._spelled(wanted.who) if wanted.who and not count else ():
            # « أحمد » writes his own name in other letters, and a name that was heard is spelled as it sounds.
            count, numbered = await self._look(replace(wanted, who=address), most)
            if count:
                break
        self._listed = [entry.number for entry in numbered] or self._listed
        self.at_hand = numbered[0].number if len(numbered) == 1 else self.at_hand
        return count, numbered

    async def _look(self, wanted: Wanted, most: int) -> tuple[int, list[Numbered]]:
        count, found = await asyncio.to_thread(self._box().look, wanted, most)
        return count, [Numbered(self._number(letter), letter) for letter in found]

    @property
    def was_asked_for_mail(self) -> bool:
        """Whether some of it was named since NEXUS was started: “what does he want?” is about that."""
        return bool(self._listed)

    def known(self, number: int) -> Letter | None:
        """A message that was listed, as it was listed."""
        return self._seen.get(number)

    async def writers(self) -> list[tuple[str, str]]:
        """Who has written lately, by name and address, without the user."""
        at, kept = self._writers
        if not kept or time.monotonic() - at > _WRITERS_SECONDS:
            mine = self.address.casefold()
            found = await asyncio.to_thread(self._box().writers)
            kept = [(name, address) for name, address in found if address.casefold() != mine]
            self._writers = time.monotonic(), kept
        return kept

    async def knows(self, address: str) -> bool:
        """Whether this address is one that somebody in the mailbox has."""
        address = address.casefold()
        seen = {one.casefold() for letter in self._seen.values() for one in (letter.address, *letter.to)}
        return address in seen or any(address == other.casefold() for _, other in await self.writers())

    async def _spelled(self, who: str) -> list[str]:
        """The addresses of those whose name sounds like this one."""
        return [address for name, address in await self.writers() if called(who, name, address)][:_MOST_ALOUD]

    async def last_from(self, who: str) -> int:
        """The number of the last message from or to somebody of this name. 0 where there is none."""
        if not who.strip():
            return 0
        mine, people = self.address.casefold(), dict[str, Numbered]()
        _, found = await self._look(Wanted(who=who), 12)
        for address in [] if found else await self._spelled(who):
            found += (await self._look(Wanted(who=address), 1))[1]
        for entry in found:
            letter = entry.letter
            sent = letter.address.casefold() == mine
            address = next(iter(letter.to), "") if sent else letter.address
            if called(who, "" if sent else letter.sender, address):
                people.setdefault(address.casefold(), entry)
        # The same person may write from two places: then it is the last one.
        names = {entry.letter.sender.casefold() for entry in people.values() if entry.letter.address.casefold() != mine}
        if len(names) > 1:
            known = [entry.letter for entry in people.values() if entry.letter.address.casefold() != mine]
            listed = ", ".join(f"{letter.sender} <{letter.address}>" for letter in known[:4])
            raise MailboxError(f"More than one person is called “{who}”: {listed}. Ask the user which one.")
        return next((entry.number for entry in people.values()), 0)

    def numbers_of(self, which: str | None) -> list[int]:
        """The numbers of those that were named last: of the first (“1”), of the last (“-1”), of the few that were said
        (“all”), or of the one that somebody of this name wrote. 0 where there is no such one."""
        if which == "all":
            return self._listed[:_MOST_ALOUD] or [0]
        if which and not re.fullmatch(r"-?\d+", which):
            return [next((n for n in self._listed if called(which, self._seen[n].sender, self._seen[n].address)), 0)]
        at = int(which or 1)
        return [self._listed[at - (at > 0)] if at and -len(self._listed) <= at <= len(self._listed) else 0]

    async def letter(self, number: int) -> Letter:
        """One of the messages that were listed, whole."""
        known = self._seen.get(number)
        if known is None:
            raise MailboxError(f"There is no e-mail with the number {number}. Look for it first.")
        whole = await asyncio.to_thread(self._box().read, known.folder, known.uid)
        self.at_hand = number
        return whole

    async def send(self, to: str, subject: str, text: str, answers: int = 0) -> bool:
        known = self._seen.get(answers)
        name = self._settings.current.interface.name
        return await asyncio.to_thread(self._box().send, to, subject, text, name, known.message_id if known else "")

    def _number(self, letter: Letter) -> int:
        key = letter.folder, letter.uid
        number = self._numbers.setdefault(key, len(self._numbers) + 1)
        self._seen[number] = letter
        return number

    # -- the calendars ------------------------------------------------------------------------

    @property
    def has_calendar(self) -> bool:
        return bool(self._settings.current.day.calendars)

    async def connect_calendar(self, address: str) -> dict[str, str]:
        """Read the calendar behind a secret address, and keep the address when there is one."""
        kept = self._settings.current.day.calendars
        if len(kept) >= _MOST_CALENDARS:
            raise CalendarError(f"NEXUS reads {_MOST_CALENDARS} calendars at most. Remove one first.")
        address = address.strip()
        if address.startswith("webcal://"):
            address = "https://" + address.removeprefix("webcal://")
        if not address.startswith("https://"):
            raise CalendarError("The secret address of a calendar begins with https://.")
        if any(self._secrets.get(_calendar_key(one.id)) == address for one in kept):
            raise CalendarError("This calendar is connected already.")
        calendar, name = await self._fetched(address)
        id = random.token_hex(4)
        self._secrets.set(_calendar_key(id), address)
        self._feeds[id] = time.monotonic(), calendar
        added = {"id": id, "name": name[:60] or str(urlsplit(address).hostname)}
        self._settings.update({"day": {"calendars": [*(one.model_dump() for one in kept), added]}})
        return added

    def forget_calendar(self, id: str) -> None:
        self._secrets.remove(_calendar_key(id))
        self._feeds.pop(id, None)
        kept = [one.model_dump() for one in self._settings.current.day.calendars if one.id != id]
        self._settings.update({"day": {"calendars": kept}})

    async def events(self, first: date, last: date) -> list[Event]:
        """What is in all the calendars on these days."""
        chosen = self._settings.current.day.calendars
        if not chosen:
            message = "No calendar is connected yet. It takes a minute, in Settings, under Your day."
            raise NotConnected(message, "fact.day.connect")
        read = await asyncio.gather(*(self._calendar(one.id, one.name) for one in chosen))
        found = [between(calendar, first, last, self.address) for calendar in read]
        # The same meeting may be in two of them.
        return sorted({event for events in found for event in events})

    def already_read(self, first: date, last: date) -> list[Event]:
        """The same from the calendars that were read a moment ago. No calendar is asked for it."""
        fresh = [feed for read, feed in self._feeds.values() if time.monotonic() - read < _STILL_TRUE]
        return sorted({event for feed in fresh for event in between(feed, first, last, self.address)})

    async def _calendar(self, id: str, name: str) -> Calendar:
        kept = self._feeds.get(id)
        if kept and time.monotonic() - kept[0] < _FEED_SECONDS:
            return kept[1]
        address = self._secrets.get(_calendar_key(id))
        if address is None and self._secrets.locked(_calendar_key(id)):
            raise NotConnected(LOCKED.format(what="the address of your calendar"), "fact.day.locked")
        if address is None:
            message = f"The address of the calendar “{name}” is gone. Connect it again in Settings."
            raise NotConnected(message, "fact.day.gone", name=name)
        try:
            calendar, _ = await self._fetched(address)
        except _PROBLEMS as error:
            raise CalendarError(f"The calendar “{name}” could not be read: {error}") from error
        self._feeds[id] = time.monotonic(), calendar
        return calendar

    async def _fetched(self, address: str) -> tuple[Calendar, str]:
        return await asyncio.to_thread(parsed, await self._web.data(address, _FEED_BYTES))

    # -- the weather --------------------------------------------------------------------------

    async def choose_place(self, name: str) -> str:
        """The city whose weather is meant when none is named. An empty name forgets it."""
        found = await self._place(name) if name.strip() else weather.Place("", "", 0, 0)
        place = {"name": found.name, "latitude": found.latitude, "longitude": found.longitude}
        self._settings.update({"day": {"place": place}})
        return found.name

    async def report(self, place: str = "") -> weather.Report:
        """The weather there, or at the user's own place. The first place asked for becomes that one."""
        chosen = self._settings.current.day.place
        if not place.strip():
            if not chosen.name:
                message = "The user's city is not known yet. Ask them for it. It is kept once it was looked up."
                raise NotConnected(message, "fact.weather.which_city")
            return await self._weather.report(weather.Place(chosen.name, "", chosen.latitude, chosen.longitude))
        found = await self._place(place)
        if not chosen.name:
            kept = {"name": found.name, "latitude": found.latitude, "longitude": found.longitude}
            self._settings.update({"day": {"place": kept}})
        return await self._weather.report(found)

    async def _place(self, name: str) -> weather.Place:
        found = await self._weather.find(name)
        if found is None:
            raise WebError(f"No place called “{name.strip()[:60]}” was found.")
        return found


def called(said: str, name: str, address: str) -> bool:
    """Whether somebody goes by this name: `ahmed` is Ahmed Alami, and so is « أحمد »."""
    whole = f"{name} {address}".casefold()
    if all(word in whole for word in said.casefold().split()):
        return bool(said.strip())
    sounds = {bones(word) for word in keys(name)}
    meant = [bones(word) for word in keys(said)]
    return bool(meant) and all(len(word) > 1 and word in sounds for word in meant)


def _mail_key(address: str, server: str) -> str:
    """The password belongs to one address at one server, and is never tried at another."""
    return f"mail {address.casefold()} {server_of(address, server).imap}"


def _calendar_key(id: str) -> str:
    return f"calendar {id}"
