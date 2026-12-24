"""Notifications that wait for their time."""

import asyncio
from datetime import datetime
from typing import Any

from nexus.application.bus import Bus
from nexus.domain.clock import now, stamp
from nexus.infrastructure.database.repositories import Notifications


class Reminders:
    def __init__(self, bus: Bus, notifications: Notifications) -> None:
        self._bus, self._notifications = bus, notifications
        self._changed = asyncio.Event()
        self._shown: set[str] = set()

    def add(self, message: str, due: datetime) -> dict[str, Any]:
        saved = self._notifications.add("reminder", message, due_at=stamp(due))
        self._changed.set()
        self._bus.publish("reminders.changed", {})
        return saved

    def remove(self, id: str) -> bool:
        removed = self._notifications.remove(id)
        self._bus.publish("reminders.changed", {})
        return removed

    def upcoming(self) -> list[dict[str, Any]]:
        return [row for row in self._notifications.upcoming() if row["due_at"] > stamp()]

    async def watch(self) -> None:
        """Sleep until the next one is due. Reminders missed while NEXUS was closed come first."""
        while True:
            waiting = [row for row in self._notifications.upcoming() if row["id"] not in self._shown]
            for row in waiting:
                if row["due_at"] <= stamp():
                    self._shown.add(row["id"])
                    self._bus.publish("notification", row)
            following = next((row for row in waiting if row["due_at"] > stamp()), None)
            pause = 3600.0
            if following:
                pause = min(
                    pause,
                    max(0.05, (datetime.fromisoformat(following["due_at"]) - now()).total_seconds()),
                )
            self._changed.clear()
            try:
                async with asyncio.timeout(pause):
                    await self._changed.wait()
            except TimeoutError:
                continue
