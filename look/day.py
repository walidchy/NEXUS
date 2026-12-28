"""The real services behind “Your day”, asked once each from a machine that reaches them. Nobody signs in anywhere."""

import asyncio
import imaplib
import smtplib
import sys
import time
from datetime import date, timedelta

from nexus.infrastructure import calendars, mailbox, weather
from nexus.infrastructure.web import Web, WebError

HOLIDAYS = "https://calendar.google.com/calendar/ical/en.ma%23holiday%40group.v.calendar.google.com/public/basic.ics"
failed: list[str] = []


def told(what: str, detail: str, fine: bool = True) -> None:
    print(f"{'ok ' if fine else 'NO '} {what}: {detail}", flush=True)
    if not fine:
        failed.append(what)


async def the_weather(web: Web) -> None:
    asked = weather.Weather(web)
    for name in ("Rabat", "Casablanca", "Fes", "Marrakesh", "Tangier", "Salé", "El Jadida", "Beni Mellal", "Laayoune", "Essaouira", "New York"):
        began = time.perf_counter()
        try:
            place = await asked.find(name)
            if place is None:
                told(name, "not found", False)
                continue
            report = await asked.report(place)
        except WebError as error:
            told(name, str(error), False)
            continue
        took = time.perf_counter() - began
        today = report.days[0]
        told(name, f"{place.name}, {place.country} ({place.latitude:.2f}, {place.longitude:.2f}): {report.now.degrees} C, {report.now.sky}; "
             f"{today.low} to {today.high}, rain {today.rain}%, wind {today.wind}; {len(report.days)} days from {today.day}; {took:.2f} s")


async def the_calendar(web: Web) -> None:
    began = time.perf_counter()
    try:
        text = await web.data(HOLIDAYS, 25_000_000)
    except WebError as error:
        told("A calendar of Google", str(error), False)
        return
    calendar, name = calendars.parsed(text)
    today = date.today()
    found = calendars.between(calendar, today, today + timedelta(days=120))
    told("A calendar of Google", f"“{name}”, {len(text)} characters, {len(calendar.events)} events, {time.perf_counter() - began:.2f} s", bool(found))
    for event in found[:6]:
        print("     ", event.begins.date(), event.title, "all day" if event.whole_day else event.begins)
    for address in ("https://calendar.google.com/calendar/ical/nobody-at-all%40example.invalid/private-0/basic.ics", "https://localhost/private.ics", "http://192.168.1.1/a.ics"):
        try:
            text = await web.data(address, 1000)
            told(address, f"answered with {len(text)} characters", False)
        except WebError as error:
            told(f"refused {address[:60]}", str(error))


def the_mailboxes() -> None:
    """Only the greeting of each server, and what it says it can do. No name and no password is sent."""
    context = mailbox.verified()
    for address in ("somebody@gmail.com", "somebody@icloud.com", "somebody@yahoo.fr"):
        server = mailbox.server_of(address)
        try:
            began = time.perf_counter()
            with imaplib.IMAP4_SSL(server.imap, 993, ssl_context=context, timeout=20) as box:
                able = " ".join(box.capabilities)
            told(f"{server.name}, reading", f"{server.imap}: {able[:160]} ({time.perf_counter() - began:.2f} s)", "IMAP4REV1" in able.upper())
            if server.smtp_port == 465:
                post = smtplib.SMTP_SSL(server.smtp, 465, context=context, timeout=20)
            else:
                post = smtplib.SMTP(server.smtp, server.smtp_port, timeout=20)
                post.starttls(context=context)
            post.ehlo()
            told(f"{server.name}, sending", f"{server.smtp}:{server.smtp_port}: {' '.join(post.esmtp_features)[:160]}", post.has_extn("auth"))
            post.quit()
        except (OSError, imaplib.IMAP4.error, smtplib.SMTPException) as error:
            told(server.name, f"{type(error).__name__}: {error}", False)


async def main() -> None:
    web = Web()
    try:
        await the_weather(web)
        await the_calendar(web)
    finally:
        await web.close()
    await asyncio.to_thread(the_mailboxes)
    print("Everything answered as NEXUS expects." if not failed else f"Not as expected: {', '.join(failed)}")
    sys.exit(1 if failed else 0)


asyncio.run(main())
