"""NEXUS acts only when it is spoken to. These fail on 0.3 and must pass after phase 1 of the plan in PROGRESS.md.

They are kept as they were handed over. Each is marked as a known failure, strictly: the day one of them passes,
the mark has to go, and the test stands guard from then on.
"""
# ruff: noqa: F811  (the room of test_assistant.py is a fixture, and a fixture is asked for by its name)

import asyncio

import pytest

from nexus.bootstrap import Nexus
from tests.test_assistant import Room, awake, room  # noqa: F401  (room is a fixture)

LONG_AFTER = 600  # seconds since NEXUS last spoke: far outside any follow-up window
PHASE_1 = pytest.mark.xfail(strict=True, reason="0.3 acts on what was not said to it. Phase 1 ends that.")


async def heard_in_the_room(room: Room, sentence: str) -> tuple[int, list[str], int]:
    """Somebody says a sentence without the name. Returns windows shown, words spoken, plans started."""
    room.clock.now += LONG_AFTER
    await room.quiet(1)
    shown, spoken = len(room.shell.did("summon")), len(room.engine.spoken)
    plans = len(room.nexus.plans.recent(100))
    await room.ask(sentence)
    await asyncio.sleep(0.3)
    return (
        len(room.shell.did("summon")) - shown,
        room.engine.spoken[spoken:],
        len(room.nexus.plans.recent(100)) - plans,
    )


@PHASE_1
@pytest.mark.parametrize("word", ["yes", "no", "ah", "go", "pardon", "are you there", "wakha"])
async def test_a_word_that_was_not_said_to_nexus_changes_nothing(room: Room, word: str) -> None:
    await awake(room)
    assert await heard_in_the_room(room, word) == (0, [], 0)


@PHASE_1
@pytest.mark.parametrize("order", ["open downloads", "turn the volume up", "what time is it"])
async def test_an_order_that_was_not_said_to_nexus_is_not_carried_out(room: Room, order: str) -> None:
    await awake(room)
    assert await heard_in_the_room(room, order) == (0, [], 0)


@PHASE_1
async def test_nobody_watching_means_one_reading_every_ten_seconds(nexus: Nexus) -> None:
    await nexus.start()
    try:
        before = len(nexus.monitor.history)
        await asyncio.sleep(4)
        seen = len(nexus.monitor.history) - before
    finally:
        for task in nexus._background:
            task.cancel()
        await asyncio.gather(*nexus._background, return_exceptions=True)
    assert seen <= 1, f"{seen} readings in 4 s while no window is connected"
