"""Watches the machine, keeps a short history and raises alerts that do not flicker."""

import asyncio
import contextlib
import itertools
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Literal

from nexus.application.bus import Bus
from nexus.domain.clock import now, stamp
from nexus.infrastructure import hardware
from nexus.infrastructure.database.repositories import Metrics, Notifications
from nexus.infrastructure.machine import Machine, ProcessView, Vitals, address
from nexus.settings import SettingsStore

if TYPE_CHECKING:
    from nexus.application.timing import Timing

log = logging.getLogger(__name__)
HISTORY = 600
# What is worth a word: a processor or a memory this full for a minute, a disk this full, a battery this low while
# it is not charging. A short peak stays quiet.
LIMITS = {"cpu": 92.0, "memory": 92.0, "disk": 95.0, "battery": 15.0}
HOLD_SECONDS = 60
# How long the readings of every minute are kept, for the charts of the Machine screen.
READINGS_KEPT = timedelta(days=7)
# Somebody sees the readings: once a second. Nobody is looking: every ten seconds is enough for alerts.
WATCHED, UNWATCHED = 1.0, 10.0
# So many readings share one look at what NEXUS takes itself, which costs more than all the rest of a reading.
OWN_EVERY = 5
CLEAR_MARGIN = 5.0
# What a part of NEXUS is called when it is the one that keeps the computer busy.
_PARTS = {"service": "its service", "model": "the model that runs on this computer", "window": "its window"}


class Alarm:
    """Raised after a reading stays past its limit, cleared once it is well below it again."""

    def __init__(self, hold: float) -> None:
        self.hold = hold
        self.since: float | None = None
        self.raised = False

    def update(self, over: bool, clear: bool, at: float) -> Literal["raised", "cleared"] | None:
        if self.raised:
            if clear:
                self.raised, self.since = False, None
                return "cleared"
            return None
        if not over:
            self.since = None
            return None
        self.since = self.since if self.since is not None else at
        if at - self.since >= self.hold:
            self.raised = True
            return "raised"
        return None


def _made_of() -> dict[str, str]:
    found = hardware.made_of()
    return {
        "system": found["system"],
        "processor": found["processor"],
        "memory": f"{found['memory_gb']}",
        "graphics": ", ".join(card["name"] for card in found["graphics"]) or "–",
    }


class Monitor:
    def __init__(
        self,
        bus: Bus,
        settings: SettingsStore,
        metrics: Metrics,
        notifications: Notifications,
        machine: Machine | None = None,
    ) -> None:
        self.machine = machine or Machine()
        self._bus, self._settings, self._metrics, self._notifications = (
            bus,
            settings,
            metrics,
            notifications,
        )
        self.history: deque[Vitals] = deque(maxlen=HISTORY)
        self._alarms: dict[str, Alarm] = {}
        self._minute: list[Vitals] = []
        self._minute_key = ""
        self.observers: list[Callable[[Vitals], None]] = []
        # Why NEXUS itself is slow to answer. It is asked of the monitor with the rest, and known by somebody else.
        self.answers: Callable[[], Awaitable[Timing]] | None = None
        self._own: float | None = None
        self._hidden = 0
        self._back = asyncio.Event()

    @property
    def latest(self) -> Vitals:
        return self.history[-1] if self.history else self.sample()

    def sample(self) -> Vitals:
        vitals = self.machine.vitals()
        vitals.own = self._own if self.watched else None
        self.history.append(vitals)
        return vitals

    @property
    def watched(self) -> bool:
        """Whether somebody can see the readings. A hidden window listens to the news like one on the screen."""
        return self._bus.watchers > self._hidden

    def windows_hidden(self, count: int) -> None:
        """So many windows of NEXUS are open and not on the screen. The shell, which hides them, says so."""
        self._hidden = count
        if self.watched:
            self._back.set()

    def look_at_itself(self) -> None:
        """What NEXUS takes, for the readings that follow."""
        self._own = round(sum(part.cpu for part in self.machine.own()), 1)

    async def watch(self) -> None:
        for reading in itertools.count():
            try:
                vitals = await asyncio.to_thread(self.sample)
                self._bus.publish("machine.vitals", vitals)
                self._store(vitals)
                for name, value in self._check(vitals):
                    await self._raise(name, value)
                for observer in self.observers:
                    observer(vitals)
                if self.watched and (self._own is None or reading % OWN_EVERY == 0):
                    await asyncio.to_thread(self.look_at_itself)
            except Exception:
                log.exception("A reading of the machine failed")
            # NEXUS listens to its own events all day. Only somebody who looks at the readings needs them every second,
            # and whoever comes back to them does not wait until the pause is over.
            self._back.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._back.wait(), WATCHED if self.watched else UNWATCHED)

    def _store(self, vitals: Vitals) -> None:
        """One averaged row per minute, so a week of history stays small."""
        key = stamp()[:16]
        if key != self._minute_key and self._minute:
            size = len(self._minute)

            def mean(field: str) -> float:
                return round(sum(getattr(row, field) for row in self._minute) / size, 1)

            self._metrics.add(
                {
                    **{field: mean(field) for field in ("cpu", "memory", "disk", "sent", "received")},
                    "battery": self._minute[-1].battery,
                }
            )
            self._metrics.prune(stamp(now() - READINGS_KEPT))
            self._minute = []
        self._minute_key = key
        self._minute.append(vitals)

    def _check(self, vitals: Vitals) -> list[tuple[str, float]]:
        """The readings that have just been past their limit for long enough to be worth a word."""
        if not self._settings.current.alerts.enabled:
            return []
        raised: list[tuple[str, float]] = []
        readings: list[tuple[str, float | None, bool]] = [
            ("cpu", vitals.cpu, True),
            ("memory", vitals.memory, True),
            ("disk", vitals.disk, True),
            ("battery", None if vitals.charging else vitals.battery, False),
        ]
        for name, value, above in readings:
            limit = LIMITS[name]
            alarm = self._alarms.setdefault(name, Alarm(HOLD_SECONDS if name in {"cpu", "memory"} else 0))
            if value is None:
                alarm.raised, alarm.since = False, None
                continue
            over = value >= limit if above else value <= limit
            clear = value < limit - CLEAR_MARGIN if above else value > limit + CLEAR_MARGIN
            change = alarm.update(over, clear, vitals.at)
            if change == "raised":
                raised.append((name, value))
            elif change == "cleared":
                self._bus.publish("machine.recovered", {"reading": name, "value": value})
        return raised

    async def _raise(self, name: str, value: float) -> None:
        titles = {
            "cpu": f"The processor has been at {value:.0f}% for a while",
            "memory": f"Memory is at {value:.0f}%",
            "disk": f"The disk is {value:.0f}% full",
            "battery": f"The battery is at {value:.0f}%",
        }
        body = ""
        if name in {"cpu", "memory"}:
            for top in await self.busiest(name, limit=1):
                share = top.cpu if name == "cpu" else top.memory
                body = f"{top.name} uses {share:.0f}%."
                if top.own and (parts := await asyncio.to_thread(self.machine.own)):
                    most = max(parts, key=lambda part: part.cpu if name == "cpu" else part.memory_bytes)
                    body = f"NEXUS itself uses {share:.0f}%, most of it for {_PARTS[most.part]}."
        note = self._notifications.add("alert", titles[name], body, {"reading": name, "value": value})
        self._bus.publish("notification", note)
        self._bus.publish("machine.alert", {"reading": name, "value": value})

    # -- answers ------------------------------------------------------------------------------

    async def busiest(self, by: str = "cpu", limit: int = 8) -> list[ProcessView]:
        """Two looks a moment apart: the first one of a process has nothing to compare with."""
        await asyncio.to_thread(self.machine.processes, 1, by)
        await asyncio.sleep(0.4)
        return await asyncio.to_thread(self.machine.processes, limit, by)

    async def diagnose(self, topic: str) -> dict[str, Any]:
        if topic == "nexus" and self.answers is not None:
            timing = await self.answers()
            facts = [{"key": f"speed.{timing.why}", "values": timing.values}]
            return {"topic": topic, "summary": timing.text, "facts": facts, "timing": timing.model_dump()}
        vitals = await asyncio.to_thread(self.sample)
        by = "memory" if topic == "memory" else "cpu"
        top = await self.busiest(by)
        causes = self._causes(vitals, top) if topic in {"machine", "slow", "cpu", "memory"} else []
        facts = self._facts(topic, vitals, top, causes)
        return {
            "topic": topic,
            "summary": causes[0]["text"]
            if causes and topic == "slow"
            else f"CPU {vitals.cpu:.0f}%, memory {vitals.memory:.0f}%, disk {vitals.disk:.0f}%",
            "facts": facts,
            "vitals": vitals.model_dump(),
            "processes": [row.model_dump() for row in top],
            "causes": causes,
        }

    @staticmethod
    def _causes(vitals: Vitals, top: list[ProcessView]) -> list[dict[str, Any]]:
        """What can slow a computer down, the strongest reason first."""
        found: list[tuple[float, str, str]] = []
        heaviest = max(top, key=lambda row: row.memory, default=None)
        if vitals.cpu >= 75 and top:
            found.append(
                (
                    vitals.cpu,
                    "cpu",
                    f"The processor is at {vitals.cpu:.0f}%, mostly because of {top[0].name} ({top[0].cpu:.0f}%).",
                )
            )
        elif max(vitals.cores, default=0) >= 95 and top:
            found.append((70, "core", f"One core is full. {top[0].name} probably cannot spread its work."))
        if vitals.memory >= 85 and heaviest:
            found.append(
                (
                    vitals.memory + (10 if vitals.swap > 40 else 0),
                    "memory",
                    f"Memory is {vitals.memory:.0f}% full. {heaviest.name} uses {heaviest.memory_bytes / 1e9:.1f} GB.",
                )
            )
        if vitals.swap >= 50:
            found.append(
                (
                    vitals.swap,
                    "swap",
                    f"The system is moving memory to the disk ({vitals.swap:.0f}% of the swap).",
                )
            )
        if vitals.disk >= 92:
            found.append((vitals.disk - 5, "disk", f"The disk has {vitals.disk_free / 1e9:.0f} GB left."))
        if vitals.battery is not None and vitals.charging is False and vitals.battery <= 20:
            found.append((60, "battery", "The battery is low, so the system may be saving power."))
        found.sort(reverse=True)
        return [{"kind": kind, "text": text} for _, kind, text in found]

    @staticmethod
    def _facts(
        topic: str, vitals: Vitals, top: list[ProcessView], causes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        gigabytes = 1024**3
        name = top[0].name if top else "–"
        hours, minutes = divmod(vitals.uptime // 60, 60)
        facts: dict[str, dict[str, Any]] = {
            "cpu": {
                "key": "fact.cpu",
                "values": {
                    "value": f"{vitals.cpu:.0f}",
                    "name": name,
                    "share": f"{top[0].cpu if top else 0:.0f}",
                },
            },
            "memory": {
                "key": "fact.memory",
                "values": {
                    "value": f"{vitals.memory:.0f}",
                    "total": f"{vitals.memory_total / gigabytes:.1f}",
                    "free": f"{(vitals.memory_total - vitals.memory_used) / gigabytes:.1f}",
                    "name": name,
                    "used": f"{(top[0].memory_bytes if top else 0) / gigabytes:.1f}",
                },
            },
            "disk": {
                "key": "fact.disk",
                "values": {
                    "value": f"{vitals.disk:.0f}",
                    "free": f"{vitals.disk_free / gigabytes:.0f}",
                },
            },
            "network": {
                "key": "fact.network",
                "values": {
                    "down": f"{vitals.received / 1024:.0f}",
                    "up": f"{vitals.sent / 1024:.0f}",
                    "address": address() or "–",
                },
            },
            "uptime": {"key": "fact.uptime", "values": {"hours": hours, "minutes": minutes}},
            "system": {"key": "fact.system", "values": _made_of() if topic == "system" else {}},
        }
        if vitals.battery is None:
            facts["battery"] = {"key": "fact.no_battery", "values": {}}
        else:
            key = "fact.battery_charging" if vitals.charging else "fact.battery"
            facts["battery"] = {"key": key, "values": {"value": f"{vitals.battery:.0f}"}}
        if topic in facts:
            return [facts[topic]]
        if topic == "slow":
            if not causes:
                return [
                    {
                        "key": "fact.not_slow",
                        "values": {"cpu": f"{vitals.cpu:.0f}", "memory": f"{vitals.memory:.0f}"},
                    }
                ]
            return [
                {
                    "key": f"cause.{cause['kind']}",
                    "values": {
                        "value": f"{vitals.cpu:.0f}"
                        if cause["kind"] in {"cpu", "core"}
                        else f"{vitals.memory:.0f}"
                        if cause["kind"] == "memory"
                        else f"{vitals.swap:.0f}",
                        "name": (max(top, key=lambda row: row.memory).name if cause["kind"] == "memory" else name)
                        if top
                        else "–",
                        "free": f"{vitals.disk_free / gigabytes:.0f}",
                    },
                }
                for cause in causes[:2]
            ]
        if topic == "processes":
            return [
                {
                    "key": "fact.processes",
                    "values": {
                        "count": vitals.processes,
                        "names": ", ".join(row.name for row in top[:3]),
                    },
                }
            ]
        wanted = ["cpu", "memory", "disk"]
        return [facts[key] for key in wanted]

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            self._store(self.latest)
