"""A short report of the day, when somebody asks for it: the weather, what is planned, the e-mails, and the work.

Everything in it can be checked: it is read from the calendar, the mailbox, the projects and the machine, and a source
that does not answer is named instead of being left out in silence. No model has a hand in it.
"""

import asyncio
from collections.abc import Awaitable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from nexus.application.day import NotConnected
from nexus.application.say import dates, say
from nexus.domain.clock import now, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import PlanState
from nexus.infrastructure.calendars import CalendarError
from nexus.infrastructure.database.repositories import Plans
from nexus.infrastructure.detect import git_state
from nexus.infrastructure.mailbox import MailboxError
from nexus.infrastructure.web import WebError
from nexus.tools.base import Fact, Toolbox, ToolError
from nexus.tools.day import agenda, mail_in_short, new_mail, planned, still_ahead, weather_said

# How long one source may take before the others are told without it, and from which hour on tomorrow counts as well.
_PATIENCE, _EVENING = 15.0, 18


class Briefing:
    def __init__(self, box: Toolbox, plans: Plans) -> None:
        self._box, self._plans = box, plans

    async def collect(self) -> dict[str, Any]:
        vitals = await asyncio.to_thread(self._box.monitor.sample)
        projects = self._box.projects.all()[:20]
        states = await asyncio.gather(*(asyncio.to_thread(git_state, Path(project.path)) for project in projects))
        yesterday = stamp(now() - timedelta(days=1))
        unfinished = [
            plan
            for state in (PlanState.FAILED, PlanState.INTERRUPTED)
            for plan in self._plans.recent(20, state=state.value)
            if plan.created_at > yesterday
        ]
        return {
            "at": stamp(),
            "day": await self._day(),
            "vitals": vitals.model_dump(),
            "projects": [
                {"id": project.id, "name": project.name, **state}
                for project, state in zip(projects, states, strict=True)
            ],
            "running": [run.view().model_dump(mode="json") for run in self._box.supervisor.runs if run.alive],
            "reminders": self._box.reminders.upcoming()[:3],
            "unfinished": [{"id": plan.id, "request": plan.request} for plan in unfinished],
        }

    # -- the day ------------------------------------------------------------------------------

    async def _day(self) -> dict[str, Any]:
        """What is connected, each asked at the same time as the others."""
        day = self._box.day
        parts: dict[str, Awaitable[list[Fact]]] = {}
        if self._box.settings.current.day.place.name:
            parts["weather"] = self._weather()
        if day.has_calendar:
            parts["calendar"] = self._planned()
        if day.has_mail:
            parts["mail"] = self._mail()
        found = await asyncio.gather(*(self._part(part) for part in parts.values()))
        told = dict(zip(parts, found, strict=True))
        return {
            "facts": [fact.model_dump() for facts in told.values() for fact in facts or ()],
            "silent": [name for name, facts in told.items() if facts is None],
            "strangers": bool({"calendar", "mail"} & set(told)),
        }

    @staticmethod
    async def _part(part: Awaitable[list[Fact]]) -> list[Fact] | None:
        try:
            async with asyncio.timeout(_PATIENCE):
                return await part
        except (ToolError, NotConnected, MailboxError, CalendarError, WebError, TimeoutError):
            return None

    async def _weather(self) -> list[Fact]:
        moment = now().astimezone()
        day = moment.date() + timedelta(days=1 if moment.hour >= _EVENING else 0)
        return [weather_said(await self._box.day.report(), day, day)]

    async def _planned(self) -> list[Fact]:
        """What is left of today, and in the evening tomorrow as well."""
        moment = now().astimezone()
        today, tomorrow = moment.date(), moment.date() + timedelta(days=1)
        evening = moment.hour >= _EVENING
        events = await planned(self._box, today, tomorrow if evening else today)
        now_left = [event for event in still_ahead(events, moment) if event.begins.date() <= today]
        facts = [] if evening and not now_left else [agenda(now_left, today, today, over=bool(events))]
        if evening:
            facts.append(agenda([event for event in events if event.begins.date() == tomorrow], tomorrow, tomorrow))
        return facts

    async def _mail(self) -> list[Fact]:
        return [mail_in_short(*await new_mail(self._box))]

    # -- the words ----------------------------------------------------------------------------

    def tell(self, facts: dict[str, Any], language: Language) -> str:
        day, vitals, gigabytes = facts["day"], facts["vitals"], 1024**3
        # Each on a line of its own: read, it is a short list, and spoken, it is the same sentences.
        lines = [say(fact["key"], language, **fact["values"]) for fact in day["facts"]]
        if day["silent"]:
            names = [say(f"brief.of_{name}", language) for name in day["silent"]]
            lines.append(say("brief.silent", language, names=", ".join(names)))
        if vitals["disk"] > 85:
            free = f"{vitals['disk_free'] / gigabytes:.0f}"
            lines.append(say("fact.disk", language, value=f"{vitals['disk']:.0f}", free=free))
        if vitals["battery"] is not None and not vitals["charging"]:
            lines.append(say("fact.battery", language, value=f"{vitals['battery']:.0f}"))
        dirty = [project["name"] for project in facts["projects"] if project["changes"]]
        if dirty:
            lines.append(say("brief.projects", language, count=len(dirty), names=", ".join(dirty[:4])))
        elif facts["projects"] and not day["facts"]:
            lines.append(say("brief.clean", language))
        if facts["running"]:
            names = [run["label"] for run in facts["running"][:4]]
            lines.append(say("brief.running", language, names=", ".join(names)))
        if facts["reminders"] and "calendar" in day["silent"] + ([] if self._box.day.has_calendar else ["calendar"]):
            # With a calendar, a reminder is told among what is planned.
            following = facts["reminders"][0]
            due = datetime.fromisoformat(following["due_at"]).astimezone()
            lines.append(say("brief.reminders", language, time=f"{due:%H:%M}", text=following["title"]))
        if facts["unfinished"]:
            lines.append(say("brief.failed", language, count=len(facts["unfinished"])))
        if not lines:
            figures = {"cpu": f"{vitals['cpu']:.0f}", "memory": f"{vitals['memory']:.0f}"}
            lines.append(say("fact.not_slow", language, **figures))
        if not (day["facts"] or day["silent"]):
            lines.append(say("brief.connect", language))
        return "\n".join(dict.fromkeys([self._hello(language), *lines]))

    def _hello(self, language: Language) -> str:
        moment = now().astimezone()
        part = (
            "morning" if 5 <= moment.hour < 12 else "evening" if moment.hour >= _EVENING or moment.hour < 4 else "day"
        )
        name = self._box.settings.current.interface.name
        today = say("brief.today", language, day=dates(moment, year=False))
        return say(f"greet.{part}", language, name=f" {name}" if name else "", fact=today)
