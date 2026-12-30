"""The next twenty-four hours, as the dial around the core shows them, and the share of the processor that is NEXUS."""

import asyncio
import contextlib
import time
from datetime import timedelta

import httpx
import pytest

from nexus.api.app import create_app
from nexus.application import monitor as module
from nexus.application.ahead import Mark, ahead
from nexus.bootstrap import Nexus
from nexus.domain.clock import now, stamp
from nexus.infrastructure.calendars import parsed
from nexus.infrastructure.machine import Part
from tests.desk import Desk
from tests.test_day import event, feed


def marks(nexus: Nexus, hours: float = 0) -> list[Mark]:
    return ahead(nexus.reminders, nexus.automations, nexus.box.day, now() + timedelta(hours=hours))


async def test_reminders_and_orders_at_an_hour_stand_on_the_dial_in_their_order(desk: Desk) -> None:
    nexus = desk.nexus
    nexus.reminders.add("Call Sara", now() + timedelta(hours=3))
    nexus.reminders.add("Next week", now() + timedelta(days=6))
    nexus.reminders.add("Leave for the train", now() + timedelta(minutes=20))
    await desk.ask("every day at 7:15 remind me to stretch")
    conversation = nexus.conversations.recent(1)[0]["id"]
    await nexus.operator.submit("yes", conversation=conversation)
    found = marks(nexus)
    assert [mark.at for mark in found] == sorted(mark.at for mark in found)
    kinds = {mark.title: mark.kind for mark in found}
    assert kinds == {"Leave for the train": "reminder", "Call Sara": "reminder", "Remind me to stretch": "order"}
    # A day later the first two are over.
    assert "Call Sara" not in {mark.title for mark in marks(nexus, 4)}


def test_a_calendar_is_shown_only_once_it_was_read_for_somebody(nexus: Nexus) -> None:
    soon = (now() + timedelta(hours=2)).astimezone()
    days = (soon.date() - now().astimezone().date()).days
    text = feed(event("1", days, f"{soon:%H:%M}", "Exam"), event("2", days + 3, "09:00", "Later"))
    assert marks(nexus) == []
    nexus.box.day._feeds["one"] = time.monotonic(), parsed(text)[0]
    assert [(mark.title, mark.kind) for mark in marks(nexus)] == [("Exam", "event")]
    # What was read yesterday may have changed since.
    nexus.box.day._feeds["one"] = time.monotonic() - 7 * 3600, parsed(text)[0]
    assert marks(nexus) == []


async def test_the_window_is_told_what_stands_ahead(nexus: Nexus) -> None:
    due = now() + timedelta(hours=1)
    nexus.reminders.add("Call Sara", due)
    app = create_app(nexus, "k" * 40)
    headers = {"Authorization": f"Bearer {'k' * 40}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://127.0.0.1:47900") as client:
        assert (await client.get("/api/day/ahead")).status_code == 401
        answer = await client.get("/api/day/ahead", headers=headers)
    assert answer.json() == [{"at": stamp(due), "title": "Call Sara", "kind": "reminder"}]


async def test_what_nexus_takes_itself_is_looked_up_only_for_somebody_who_sees_it(
    nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monitor, looks = nexus.monitor, list[int]()

    def own() -> list[Part]:
        looks.append(1)
        return [
            Part(part="service", cpu=1.2, memory_bytes=1, count=1),
            Part(part="window", cpu=2.4, memory_bytes=1, count=4),
        ]

    monkeypatch.setattr(monitor.machine, "own", own)
    monkeypatch.setattr(module, "WATCHED", 0.01)
    monkeypatch.setattr(module, "UNWATCHED", 0.01)

    async def watched(readings: int) -> None:
        until, watching = len(monitor.history) + readings, asyncio.create_task(monitor.watch())
        async with asyncio.timeout(20):
            while len(monitor.history) < until:
                await asyncio.sleep(0.005)
        watching.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watching

    await watched(3)
    assert not looks and monitor.latest.own is None
    async with nexus.bus.subscribe(watching=True):
        await watched(2 * module.OWN_EVERY + 1)
        assert monitor.latest.own == 3.6
    # One look serves several readings: it costs more than all the rest of them.
    assert len(looks) <= 3
