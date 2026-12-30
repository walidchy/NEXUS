"""Where the time of an answer goes, and who is to blame for it."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from nexus.application.say import PHRASES, say
from nexus.application.timing import Speed, Timing, judged, measured
from nexus.domain.language.types import Language
from nexus.infrastructure.machine import ProcessView, Vitals
from nexus.providers import line
from nexus.providers.base import ModelError
from nexus.providers.line import Seen
from nexus.voice.recorder import Recorder
from tests.desk import Desk
from tests.fakes import ScriptedService


def turn(at: float, ending: int, reading: int, thinking: int, voice: int, cpu: int | None = 20) -> list[dict[str, Any]]:
    """The lines of the flight recorder for one sentence that was answered aloud."""
    waited = ending + reading
    return [
        {"run": "1", "t": at, "kind": "heard", "read_ms": reading, "waited_ms": waited, "cpu": cpu},
        {"run": "1", "t": at + 0.001, "kind": "decision", "to_nexus": True},
        {"run": "1", "t": at + 0.02, "kind": "reply", "plan": True},
        {
            "run": "1",
            "t": at + 0.001 + (thinking + voice) / 1000,
            "kind": "audio",
            "kind_of": "speech",
            "made_ms": voice,
        },
    ]


class Service(ScriptedService):
    private, label = False, "Claude Haiku 4.5"

    def __init__(self, journey_ms: float | None = 40, lost: int = 0) -> None:
        super().__init__()
        self.line = Seen()
        self.line._journeys.extend([journey_ms] if journey_ms is not None else [])
        for _ in range(lost):
            self.line.was_lost()


def row(name: str, cpu: float, own: bool = False) -> ProcessView:
    return ProcessView(pid=1, name=name, cpu=cpu, memory=1, memory_bytes=1, user="", started_at=0, own=own)


BUSIEST = [row("chrome", 31), row("NEXUS", 6, own=True), row("Code", 4)]


def test_every_stage_of_a_turn_is_told_apart() -> None:
    found = measured(turn(10, 500, 300, 1600, 400) + turn(20, 500, 200, 1500, 300) + turn(30, 600, 900, 9000, 350))
    assert {stage.id: stage.ms for stage in found.stages} == {
        "ending": 500,
        "reading": 300,
        "thinking": 1600,
        "voice": 350,
    }
    assert (found.turns, found.total_ms, found.busy, found.service) == (3, 2750, 20, "")


def test_what_was_not_for_nexus_or_not_answered_aloud_is_no_turn() -> None:
    lines = turn(10, 500, 300, 1600, 400)
    lines[1]["to_nexus"] = False
    silent = turn(20, 500, 300, 1600, 400)[:3]
    work = turn(30, 500, 300, 45_000, 400)  # it worked, and said so at the end
    old = turn(90, 500, 300, 900, 400)
    del old[3]["made_ms"]  # written by an earlier version
    assert measured(lines + silent + work + old).turns == 0
    assert measured([]).stages == []


@pytest.mark.parametrize(
    ("turns", "service", "cpu", "why", "says"),
    [
        ((500, 300, 1600, 400), Service(), 20, "service", "Claude Haiku 4.5 thinking: 1.6 of 2.8 seconds"),
        ((500, 300, 1600, 400), Service(journey_ms=640), 20, "line", "takes 640 milliseconds to reach Claude"),
        ((500, 300, 1600, 400), Service(lost=4), 20, "line", "4 answers were lost"),
        ((500, 300, 1600, 400), Service(), 96, "computer", "96% busy, and I take 6% of it. chrome takes the most: 31%"),
        ((500, 900, 300, 1400), None, 40, "itself", "take 2.3 of 3.1 seconds"),
        ((500, 200, 100, 300), Service(), 20, "fine", "I answer 1.1 seconds after your last word"),
        ((1900, 100, 100, 100), None, 20, "fine", "2.2 seconds"),
    ],
)
def test_the_verdict_names_what_can_be_helped_first(
    turns: tuple[int, int, int, int], service: Service | None, cpu: int, why: str, says: str
) -> None:
    lines = [line for at in (10, 40, 70) for line in turn(at, *turns, cpu=cpu)]
    found = judged(measured(lines, service), 10, BUSIEST)
    assert found.why == why and says in found.text


def test_without_turns_only_what_is_known_now_is_said() -> None:
    assert judged(measured([]), 20, BUSIEST).why == "unknown"
    assert judged(measured([]), 97, BUSIEST).why == "computer"
    assert judged(measured([], Service(journey_ms=900)), 20, BUSIEST).why == "line"
    # A model on this computer has no line that could be weak.
    assert judged(measured([], ScriptedService()), 20, []).why == "unknown"


def test_every_verdict_can_be_said_in_every_language() -> None:
    values = Timing(service="Claude").values
    keys = [key for key in PHRASES if key.startswith("speed.")]
    assert len(keys) == 6
    for key in keys:
        for language in Language:
            assert "{" not in say(key, language, **values)


async def test_only_the_last_day_counts(tmp_path: Path) -> None:
    moment = datetime.now(UTC)
    recorder = Recorder(tmp_path)

    async def busiest() -> list[ProcessView]:
        return BUSIEST

    for hours, thinking in ((30, 9000), (1, 1600), (1, 1600), (1, 1600)):
        for line_ in turn(recorder._clock(), 500, 300, thinking, 400):
            kind, facts = line_.pop("kind"), {key: value for key, value in line_.items() if key not in {"run", "t"}}
            recorder.note(kind, **facts)
        lines = (recorder.file or tmp_path).read_text().splitlines()
        stamp = (moment - timedelta(hours=hours)).isoformat(timespec="milliseconds")
        made = [text.replace(text.split('"')[3], stamp) for text in lines[-4:]]
        (recorder.file or tmp_path).write_text("\n".join([*lines[:-4], *made]) + "\n")
    speed = Speed(recorder, lambda: None, Vitals.model_construct(cpu=10).model_copy, busiest)
    assert (await speed.told()).turns == 3


# -- the line knows itself ----------------------------------------------------------------------


async def test_a_line_remembers_its_journeys_and_forgets_what_was_lost_an_hour_ago() -> None:
    now = [0.0]
    seen = Seen(lambda: now[0])
    assert (seen.journey_ms, seen.lost) == (None, 0)
    for took in (0.04, 0.05, 0.9):
        await seen._trace("connection.connect_tcp.started", {})
        now[0] += took
        await seen._trace("connection.connect_tcp.complete", {})
        await seen._trace("connection.start_tls.complete", {})
    assert seen.journey_ms == 50
    seen.was_lost()
    now[0] += 3000
    seen.was_lost()
    assert seen.lost == 2
    now[0] += 700
    assert seen.lost == 1


async def test_every_request_of_a_line_is_followed() -> None:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        way = line.Line(client, "https://service.example/")
        assert await way.open()
        await client.get("https://service.example/", timeout=3)
    assert [request.extensions["trace"] for request in asked] == [way.seen._trace] * 2
    assert asked[1].extensions["timeout"]["read"] == 3


async def test_an_answer_that_was_lost_is_counted_and_a_busy_service_is_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(line, "PAUSES", (0.0, 0.0, 0.0))
    seen, why = Seen(), iter(["offline", "busy", "offline", ""])

    async def ask() -> Any:
        if problem := next(why):
            raise ModelError("gone", problem)  # type: ignore[arg-type]
        yield "Hello"

    assert [piece async for piece in line.insisted(ask, seen.was_lost)] == ["Hello"]
    assert seen.lost == 2


# -- and it can be asked ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        *("why are you so slow?", "Why are you slow", "why do you take so long?", "what takes you so long"),
        *("is it my wifi or my pc?", "pourquoi es-tu si lent ?", "pourquoi tu mets longtemps ?"),
        *("3lach nta t9il?", "3lach kat3etel?", "c'est ma connexion ou mon ordinateur ?"),
    ],
)
async def test_it_says_itself_why_it_is_slow(desk: Desk, said: str) -> None:
    plan, _ = await desk.ask(said)
    assert [(step.tool, step.params) for step in plan.steps] == [("machine.report", {"topic": "nexus"})]
    assert desk.model.asked == [] and plan.reply


@pytest.mark.parametrize("said", ["why is my computer slow?", "pourquoi mon pc est lent ?", "3lach lpc t9il?"])
async def test_a_slow_computer_is_another_question(desk: Desk, said: str) -> None:
    plan, _ = await desk.ask(said)
    assert [step.params for step in plan.steps] == [{"topic": "slow"}]
