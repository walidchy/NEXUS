"""Where the time of an answer goes: into waiting for the end of a sentence, into this computer, or into the line and the
service behind it.

The flight recorder has a line for every stage of a turn, the line to the service knows how long a journey takes, and the
monitor how busy the processor was. Together they answer “is it my Wi-Fi or my computer?”, which nobody can tell from
outside. Nothing is measured for it, and nothing leaves the computer.
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel

from nexus.application.say import say
from nexus.domain.language.types import Language
from nexus.infrastructure.machine import ProcessView, Vitals
from nexus.providers.base import LanguageModel
from nexus.voice import recorder
from nexus.voice.recorder import Recorder
from nexus.voice.report import turns

# What was measured today says how it is now. Of a day with fewer turns than this nothing is said.
_LATELY, _LAST, _FEW = timedelta(hours=24), 20, 3
# A journey to the service and back, in milliseconds, and the answers that were lost in an hour. A good line takes less than
# a tenth of a second and loses none.
_FAR, _LOST = 250, 3
# The share of the processor from which on everything waits for it.
_BUSY = 85
# An answer that comes sooner than this, in milliseconds, is not slow, whatever took the most of it.
_SOON = 1500

StageId = Literal["ending", "reading", "thinking", "voice"]
Why = Literal["unknown", "line", "computer", "itself", "service", "fine"]


class Stage(BaseModel):
    id: StageId
    ms: int


class Taker(BaseModel):
    """A program, and its share of the processor now. All of NEXUS is one."""

    name: str
    cpu: float
    own: bool


class Timing(BaseModel):
    """The middle value of every stage, over the last turns of today."""

    turns: int = 0
    stages: list[Stage] = []
    total_ms: int = 0
    # Who thinks, when that is a service: “Claude Haiku 4.5”. Empty for a model on this computer, and for none.
    service: str = ""
    journey_ms: int | None = None
    lost: int = 0
    # How much of the processor was at work while somebody talked with NEXUS.
    busy: int | None = None
    # Who takes the most of it now.
    taking: list[Taker] = []
    why: Why = "unknown"
    text: str = ""

    @property
    def values(self) -> dict[str, str | int]:
        """What the sentence about it is made of (`speed.…` in `say.py`)."""
        took = {stage.id: stage.ms for stage in self.stages}
        own, other = (next((one for one in self.taking if one.own is mine), None) for mine in (True, False))
        return {
            "total": _seconds(self.total_ms),
            "service": self.service or "–",
            "thinking": _seconds(took.get("thinking", 0)),
            "here": _seconds(took.get("reading", 0) + took.get("voice", 0)),
            "journey": self.journey_ms or 0,
            "lost": self.lost,
            "busy": self.busy or 0,
            "most": other.name if other else "–",
            "share": round(other.cpu) if other else 0,
            "own": round(own.cpu) if own else 0,
        }


def _seconds(milliseconds: int) -> str:
    return f"{milliseconds / 1000:.1f}"


class Speed:
    def __init__(
        self,
        recorder: Recorder,
        model: Callable[[], LanguageModel | None],
        vitals: Callable[[], Vitals],
        busiest: Callable[[], Awaitable[list[ProcessView]]],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._recorder, self._model, self._vitals, self._busiest, self._clock = recorder, model, vitals, busiest, clock

    async def told(self) -> Timing:
        lines = await asyncio.to_thread(recorder.read, self._recorder.file, self._clock() - _LATELY)
        return judged(measured(lines, self._model()), self._vitals().cpu, await self._busiest())


def measured(lines: Iterable[dict[str, Any]], model: LanguageModel | None = None) -> Timing:
    """The last turns that were answered aloud, and what is known of the way to the model."""
    lately = turns(lines)[-_LAST:]
    found = Timing(turns=len(lately))
    if model is not None and not model.private:
        found.service = model.label
        if seen := model.line:
            found.journey_ms, found.lost = seen.journey_ms, seen.lost
    if not lately:
        return found
    names: tuple[StageId, ...] = ("ending", "reading", "thinking", "voice")
    found.stages = [Stage(id=name, ms=_middle([turn[name] for turn in lately])) for name in names]
    found.total_ms = sum(stage.ms for stage in found.stages)
    if busy := [turn["cpu"] for turn in lately if turn["cpu"] is not None]:
        found.busy = _middle(busy)
    return found


def _middle(values: list[float]) -> int:
    ordered = sorted(values)
    return round(ordered[len(ordered) // 2])


def judged(found: Timing, cpu: float, busiest: list[ProcessView]) -> Timing:
    """What to blame, in the order in which it can be helped: the line, a computer that has too much to do, and then
    whoever takes the largest part."""
    found.taking = [Taker(name=row.name, cpu=row.cpu, own=row.own) for row in busiest]
    took = {stage.id: stage.ms for stage in found.stages}
    here = took.get("reading", 0) + took.get("voice", 0)
    busy = max(found.busy or 0, 0) if found.turns else round(cpu)
    if found.service and ((found.journey_ms or 0) >= _FAR or found.lost >= _LOST):
        found.why = "line"
    elif busy >= _BUSY:
        found.why, found.busy = "computer", busy
    elif found.turns < _FEW:
        found.why = "unknown"
    elif found.total_ms <= _SOON:
        found.why = "fine"
    elif found.service and took["thinking"] >= max(here, took["ending"]):
        found.why = "service"
    else:
        found.why = "itself" if here >= took["ending"] else "fine"
    found.text = say(f"speed.{found.why}", Language.ENGLISH, **found.values)
    return found
