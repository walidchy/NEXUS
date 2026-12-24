"""A short report from things that can be checked: the machine, the projects, the calendar of reminders."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from nexus.application.say import join, say
from nexus.domain.clock import now, stamp
from nexus.domain.language.types import Language
from nexus.domain.plan import PlanState
from nexus.infrastructure.database.repositories import Plans
from nexus.infrastructure.detect import git_state
from nexus.tools.base import Toolbox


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
            "vitals": vitals.model_dump(),
            "projects": [
                {"id": project.id, "name": project.name, **state}
                for project, state in zip(projects, states, strict=True)
            ],
            "running": [run.view().model_dump(mode="json") for run in self._box.supervisor.runs if run.alive],
            "reminders": self._box.reminders.upcoming()[:3],
            "unfinished": [{"id": plan.id, "request": plan.request} for plan in unfinished],
        }

    def tell(self, facts: dict[str, Any], language: Language) -> str:
        vitals = facts["vitals"]
        gigabytes = 1024**3
        lines = (
            [
                say(
                    "fact.disk",
                    language,
                    value=f"{vitals['disk']:.0f}",
                    free=f"{vitals['disk_free'] / gigabytes:.0f}",
                )
            ]
            if vitals["disk"] > 85
            else []
        )
        if vitals["battery"] is not None and not vitals["charging"]:
            lines.append(say("fact.battery", language, value=f"{vitals['battery']:.0f}"))
        dirty = [project["name"] for project in facts["projects"] if project["changes"]]
        if dirty:
            lines.append(say("brief.projects", language, count=len(dirty), names=", ".join(dirty[:4])))
        elif facts["projects"]:
            lines.append(say("brief.clean", language))
        if facts["running"]:
            lines.append(
                say(
                    "brief.running",
                    language,
                    names=", ".join(run["label"] for run in facts["running"][:4]),
                )
            )
        if facts["reminders"]:
            following = facts["reminders"][0]
            due = datetime.fromisoformat(following["due_at"]).astimezone()
            lines.append(say("brief.reminders", language, time=f"{due:%H:%M}", text=following["title"]))
        if facts["unfinished"]:
            lines.append(say("brief.failed", language, count=len(facts["unfinished"])))
        return join(lines) or say(
            "fact.not_slow", language, cpu=f"{vitals['cpu']:.0f}", memory=f"{vitals['memory']:.0f}"
        )
