"""The whole hands-free voice, with the real models, in a room made of numbers.

A person calls NEXUS by its name, is greeted, asks, is answered aloud, asks again without the name, speaks over
NEXUS, and sends it back to rest. The wake detector, the detector of speech, the hearing and the voice are
the real ones. Only the air is not: the microphone is fed sound at the pace of a real one, and what the
loudspeaker plays comes back into it softer and a moment later, as it does on a laptop.

It needs the downloaded models and about two minutes:

    NEXUS_TEST_MODELS=<the models folder of an installed NEXUS> pytest tests/test_room.py
"""

import asyncio
import contextlib
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nexus.bootstrap import Nexus, build
from nexus.infrastructure.sound import BLOCK, RATE, Pcm, Wave
from nexus.voice.assistant import Mode
from nexus.voice.wake import MODELS as DETECTORS
from tests.fakes import FakeHands, FakeHost

FOLDER = os.environ.get("NEXUS_TEST_MODELS")
pytestmark = pytest.mark.skipif(
    not FOLDER or not (DETECTORS / "wake.npz").is_file(),
    reason="needs NEXUS_TEST_MODELS and the wake phrase detector",
)

# How loud the loudspeaker is in its own microphone, next to a person at arm's length.
ECHO = 0.5
AWAKE = {Mode.LISTENING, Mode.HEARING, Mode.THINKING, Mode.SPEAKING}


def at_16k(sound: Wave, rate: int) -> Wave:
    places = np.arange(0, len(sound) - 1, rate / RATE)
    return np.interp(places, np.arange(len(sound)), sound).astype(np.float32)


class Air:
    """What reaches the microphone: the person, the loudspeaker, and the hum of a room."""

    def __init__(self) -> None:
        self.person, self.echo, self.at = np.zeros(RATE * 600, np.float32), np.zeros(RATE * 600, np.float32), 0
        self._hum = np.random.default_rng(5)

    def add(self, into: Wave, sound: Wave, seconds_from_now: float = 0.0) -> None:
        begin = self.at + int(seconds_from_now * RATE)
        into[begin : begin + len(sound)] += sound[: len(into) - begin]

    def block(self) -> Pcm:
        mixed = self.person[self.at : self.at + BLOCK] + self.echo[self.at : self.at + BLOCK]
        self.at += BLOCK
        mixed = mixed + self._hum.normal(0, 0.001, BLOCK)
        return np.clip(mixed * 32767, -32768, 32767).astype(np.int16)


class Microphone:
    def __init__(self, air: Air) -> None:
        self.air, self.hear = air, None
        self.opened = 0

    def devices(self) -> list[str]:
        return ["The room"]

    def open(self, device: str, hear: Callable[[Pcm], None], lost: Callable[[], None]) -> None:
        self.hear, self.opened = hear, self.opened + 1

    def close(self) -> None:
        self.hear = None

    async def run(self) -> None:
        """One block every 80 ms, as a sound card gives them."""
        loop = asyncio.get_running_loop()
        due = loop.time()
        while True:
            due += BLOCK / RATE
            await asyncio.sleep(max(0.0, due - loop.time()))
            block = self.air.block()
            if self.hear:
                self.hear(block)


class Loudspeaker:
    def __init__(self, air: Air) -> None:
        self.air, self.stopped = air, 0
        self.playing: list[tuple[asyncio.TimerHandle, Callable[[], None]]] = []
        self.seconds = 0.0

    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        heard = at_16k(np.asarray(sound, np.float32), rate) * volume * ECHO
        self.air.add(self.air.echo, heard, 0.04)
        self.seconds += len(sound) / rate
        loop = asyncio.get_running_loop()

        def finished() -> None:
            self.playing[:] = [(timer, call) for timer, call in self.playing if call is not done]
            done()

        self.playing.append((loop.call_later(len(sound) / rate, finished), done))

    def stop(self) -> None:
        if not self.playing:
            return
        self.stopped += 1
        self.air.echo[self.air.at :] = 0
        playing, self.playing = self.playing, []
        for timer, done in playing:
            timer.cancel()
            done()


class Room:
    def __init__(
        self, nexus: Nexus, host: FakeHost, air: Air, microphone: Microphone, loudspeaker: Loudspeaker
    ) -> None:
        self.nexus, self.host, self.air, self.microphone, self.loudspeaker = nexus, host, air, microphone, loudspeaker
        self.lines: dict[str, Wave] = {}
        self.modes: list[tuple[str, str]] = []
        self.said: list[str] = []
        # Where in the air the person's last sentence ends, and where the air was when NEXUS woke to its name.
        self.ends = self.woke = 0

    @property
    def view(self) -> Any:
        return self.nexus.assistant.view

    async def learn(self, *lines: str) -> None:
        """The person's sentences, in a voice that is not the one NEXUS speaks with."""
        own = self.nexus.settings.current.voice.speaker
        self.nexus.settings.update({"voice": {"speaker": "rigel"}})
        for line in lines:
            sound, rate = await self.nexus.voice.sound(line, "en")
            quiet = at_16k(sound, rate)
            # Without the silence a voice leaves around a sentence, so that its end is where the last word ends.
            loud = np.flatnonzero(np.abs(quiet) > 0.02 * float(np.abs(quiet).max()))
            quiet = quiet[loud[0] : loud[-1] + 1]
            self.lines[line] = quiet / max(1e-3, float(np.abs(quiet).max())) * 0.3
        self.nexus.settings.update({"voice": {"speaker": own}})

    def say(self, line: str, louder: float = 1.0) -> None:
        self.air.add(self.air.person, self.lines[line] * louder, 0.1)
        self.ends = self.air.at + int(0.1 * RATE) + len(self.lines[line])

    async def until(self, what: str, check: Callable[[], bool], seconds: float = 20.0) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if check():
                return
            await asyncio.sleep(0.04)
        pytest.fail(
            f"{what} did not happen in {seconds:.0f} s. NEXUS is {self.view.mode.value}, "
            f"heard “{self.view.heard}”, said “{self.view.said}”, problem “{self.view.problem}”. "
            f"It went through: {' > '.join(f'{mode}({by})' for mode, by in self.modes[-14:])}"
        )

    async def rests(self, seconds: float = 30.0) -> None:
        """Until NEXUS has finished speaking and listens again."""
        await self.until(
            "listening again", lambda: self.view.mode is Mode.LISTENING and not self.loudspeaker.playing, seconds
        )
        # A person takes a breath before the next sentence. For a third of a second after its own last word,
        # NEXUS hears nothing: the room still holds its voice.
        await asyncio.sleep(0.5)


@pytest.fixture
async def room(tmp_path: Path) -> AsyncIterator[Room]:
    air, host = Air(), FakeHost()
    microphone, loudspeaker = Microphone(air), Loudspeaker(air)
    nexus = build(
        tmp_path / "data",
        host=host,
        hands=FakeHands(),
        applications=host.applications(),
        microphone=microphone,  # type: ignore[arg-type]
        loudspeaker=loudspeaker,
    )
    nexus.downloads.folder = Path(str(FOLDER))
    nexus.settings.update({"interface": {"name": "Walid"}})
    found = Room(nexus, host, air, microphone, loudspeaker)

    async def follow() -> None:
        async with nexus.bus.subscribe() as events:
            while True:
                event = await events.get()
                if event.type == "voice.changed":
                    if event.data["mode"] == "listening" and found.modes and found.modes[-1][0] == "sleeping":
                        found.woke = air.at
                    found.modes.append((event.data["mode"], event.data["by"]))
                    if event.data["said"] and event.data["said"] not in found.said[-1:]:
                        found.said.append(event.data["said"])

    await found.learn(
        *("Hey Jarvis.", "What is consuming my RAM?", "Open my downloads folder.", "Who are you?", "Go to sleep."),
        *("Hey Jarvis, open my downloads folder.", "Repeat that.", "Speak more slowly.", "Keep listening."),
        *("I told her we would come on Sunday.", "Switch to French.", "Stop everything you started."),
    )
    tasks = [asyncio.create_task(work) for work in (follow(), microphone.run(), nexus.assistant.run())]
    await asyncio.sleep(0.2)
    nexus.bus.publish(
        "settings.changed",
        nexus.settings.update(
            {"voice": {"microphone": True, "wake_word": True, "claps": True, "follow_up_seconds": 10}}
        ),
    )
    yield found
    for task in tasks:
        task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await asyncio.gather(*tasks, return_exceptions=True)
    await nexus.operator.wait()
    nexus.database.close()


async def test_a_whole_conversation_without_touching_anything(room: Room) -> None:
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )

    # A minute of an ordinary room, and of a person who is not talking to NEXUS, wakes nothing.
    room.say("What is consuming my RAM?")
    await asyncio.sleep(4)
    assert room.view.mode is Mode.SLEEPING, "it woke without being called"

    # Called by its name, and nothing after it: it greets by name.
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    assert room.view.by == "phrase"
    assert room.view.phrase == "hey_jarvis"
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    assert "Walid" in room.view.said
    await room.rests()

    # An order. No name, no click.
    room.say("What is consuming my RAM?")
    await room.until("hearing the question", lambda: "ram" in room.view.heard.lower(), 15)
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory" in room.view.said, 20)
    await room.rests()

    # A second one, still without the name.
    room.say("Open my downloads folder.")
    await room.until("opening the folder", lambda: any(path.endswith("Downloads") for path in room.host.opened), 20)
    await room.rests()

    # It says its own name aloud, into its own microphone, and does not take that for a call.
    stops, wakes = room.loudspeaker.stopped, sum(1 for mode, by in room.modes if by == "phrase" and mode == "listening")
    room.say("Who are you?")
    await room.until("saying who it is", lambda: room.view.mode is Mode.SPEAKING and "NEXUS" in room.view.said, 20)
    await room.rests()
    assert room.loudspeaker.stopped == stops, "it interrupted itself"

    # Spoken over, by its name: it stops talking and listens.
    room.say("What is consuming my RAM?")
    await room.until("speaking again", lambda: room.view.mode is Mode.SPEAKING and "Memory" in room.view.said, 20)
    await asyncio.sleep(1.0)
    room.say("Hey Jarvis.", louder=2.0)
    await room.until("being interrupted", lambda: room.loudspeaker.stopped > stops, 6)
    await room.until("listening after the interruption", lambda: room.view.mode in {Mode.LISTENING, Mode.HEARING}, 4)
    assert sum(1 for mode, by in room.modes if by == "phrase" and mode == "listening") > wakes

    # And back to rest, with the microphone still open for the next call.
    await asyncio.sleep(1.2)
    room.say("Go to sleep.")
    await room.until("going back to rest", lambda: room.view.mode is Mode.SLEEPING, 20)
    assert room.view.microphone
    assert room.microphone.hear is not None


async def test_the_microphone_is_closed_the_moment_it_is_turned_off(room: Room) -> None:
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    room.nexus.bus.publish("settings.changed", room.nexus.settings.update({"voice": {"microphone": False}}))
    await room.until("the microphone closing", lambda: room.microphone.hear is None, 2)
    assert room.view.mode is Mode.OFF
    assert not room.view.microphone
    # Called again, nothing hears it.
    room.say("Hey Jarvis.")
    await asyncio.sleep(3)
    assert room.view.mode is Mode.OFF


async def test_the_order_may_follow_the_name_in_one_breath(room: Room, capsys: pytest.CaptureFixture[str]) -> None:
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )
    room.say("Hey Jarvis, open my downloads folder.")
    await room.until("opening the folder", lambda: any(path.endswith("Downloads") for path in room.host.opened), 25)
    assert room.view.by == "phrase"
    await room.rests()
    assert "downloads" in room.view.heard.lower()
    assert "jarvis" not in room.view.heard.lower(), "its name is not part of the order"
    assert not any("Walid" in said for said in room.said), f"an order was answered with a greeting: {room.said}"

    # How long after the last sound of its name NEXUS is awake. The name alone, so that nothing follows it.
    await asyncio.sleep(1.2)
    room.say("Go to sleep.")
    await room.until("going back to rest", lambda: room.view.mode is Mode.SLEEPING, 20)
    await asyncio.sleep(2.5)
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    with capsys.disabled():
        print(f"\n      awake {(room.woke - room.ends) / RATE:+.2f} s after the end of “Hey Jarvis”, in this room")
    assert -0.5 < (room.woke - room.ends) / RATE < 1.0


async def test_what_is_said_to_nexus_itself_is_understood_when_it_is_spoken(room: Room) -> None:
    """The words for NEXUS itself, through the real hearing: stay, say it again, speak another way, stop everything."""
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )
    # A conversation that ends by itself, so that “keep listening” has something to change.
    room.nexus.bus.publish("settings.changed", room.nexus.settings.update({"voice": {"keep_listening": False}}))
    voice = lambda: room.nexus.settings.current.voice  # noqa: E731
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    await room.rests()

    room.say("What is consuming my RAM?")
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory" in room.view.said, 20)
    answer = room.view.said
    await room.rests()
    spoken = room.loudspeaker.seconds
    room.say("Repeat that.")
    await room.until("hearing “repeat that”", lambda: "repeat" in room.view.heard.lower())
    await room.until("saying it again", lambda: room.loudspeaker.seconds > spoken + 1 and room.view.said == answer)
    await room.rests()

    room.say("Speak more slowly.")
    await room.until("slowing down", lambda: voice().speed == 0.85)
    await room.rests()

    room.say("Keep listening.")
    await room.until("staying in the conversation", lambda: room.view.staying)
    await room.rests()
    # Longer than the conversation would have lasted, and longer than what is said still counts as said to NEXUS.
    await asyncio.sleep(14)
    assert room.view.mode is Mode.LISTENING, "it went to sleep although it was told to stay"

    # Somebody in the room says something to somebody else.
    heard, said = room.view.heard, len(room.said)
    room.say("I told her we would come on Sunday.")
    await asyncio.sleep(7)
    assert room.view.mode is Mode.LISTENING
    assert (room.view.heard, len(room.said)) == (heard, said), "it took a sentence of the room for an order"

    room.say("Stop everything you started.")
    await room.until("the emergency stop", lambda: "Nothing was running" in room.view.said)
    await room.rests()

    room.say("Switch to French.")
    await room.until("changing language", lambda: room.nexus.settings.current.interface.reply_in == "fr")
    await room.until("saying so in French", lambda: "français" in room.view.said)
    await room.rests()

    room.say("Go to sleep.")
    await room.until("going back to rest", lambda: room.view.mode is Mode.SLEEPING, 20)
    assert not room.view.staying
