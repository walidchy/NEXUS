"""The whole hands-free voice, with the real models, in a room made of numbers.

A person calls NEXUS by its name, is greeted, asks, is answered aloud, asks again without the name, speaks over
NEXUS, and sends it back to rest. The wake detector, the detector of speech, the hearing and the voice are
the real ones. Only the air is not: the microphone is fed sound at the pace of a real one, and what the
loudspeaker plays comes back into it softer and a moment later, as it does on a laptop.

It needs the downloaded models and about six minutes. The longest conversation takes more than the minute and a half
that any other test may take, and each holds a whole set of models, so on 8 GB they are run one at a time:

    NEXUS_TEST_MODELS=<the models folder of an installed NEXUS> \\
        pytest tests/test_room.py::<one test> -o faulthandler_timeout=400
"""

import asyncio
import contextlib
import io
import json
import os
import re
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


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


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

    def open(self, device: str, hear: Callable[[Pcm], None], lost: Callable[[], None], plain: Any = None) -> bool:
        self.hear, self.opened = hear, self.opened + 1
        return False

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
        # How loud it is in its own microphone. With headphones on, not at all.
        self.echo = ECHO
        self.playing: list[tuple[asyncio.TimerHandle, Callable[[], None]]] = []
        self.seconds = 0.0
        # When each sound began, on the clock of the computer, and how long it is.
        self.began: list[tuple[float, float]] = []

    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        heard = at_16k(np.asarray(sound, np.float32), rate) * volume * self.echo
        self.air.add(self.air.echo, heard, 0.04)
        self.seconds += len(sound) / rate
        self.began.append((time.monotonic(), len(sound) / rate))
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


class Told(io.StringIO):
    """Stands where the desktop window reads what the service tells it: one line of JSON for each thing to do."""

    def __init__(self, told: list[str]) -> None:
        super().__init__()
        self._told = told

    def write(self, text: str) -> int:
        for told in (json.loads(line) for line in text.splitlines() if line.strip()):
            self._told.append(told["do"] + (" everything" if told.get("everything") else ""))
        return len(text)


class Room:
    def __init__(
        self, nexus: Nexus, host: FakeHost, air: Air, microphone: Microphone, loudspeaker: Loudspeaker
    ) -> None:
        self.nexus, self.host, self.air, self.microphone, self.loudspeaker = nexus, host, air, microphone, loudspeaker
        self.lines: dict[str, Wave] = {}
        self.modes: list[tuple[str, str]] = []
        self.said: list[str] = []
        # When NEXUS began to show each of its sentences, and what the desktop window was told to do.
        self.shown: list[tuple[float, str]] = []
        self.told: list[str] = []
        # Where in the air the person's last sentence ends, and where the air was when NEXUS woke to its name.
        self.ends = self.woke = 0
        self.ended = 0.0

    @property
    def view(self) -> Any:
        return self.nexus.assistant.view

    @property
    def window(self) -> str:
        """The last thing that was said to the windows: to come, or to go."""
        return next(told for told in reversed(self.told) if told.startswith(("summon", "dismiss")))

    async def learn(self, *lines: str) -> None:
        """The person's sentences, in a voice that is not the one NEXUS speaks with.

        The voice that plays the person swallows a word now and then: one time in ten “Switch to French” comes
        out as “Switch”. A sentence is made again until the hearing writes it as it was meant, so that what is
        tried in this room is NEXUS, and not the diction of the one who speaks to it.
        """
        voice = self.nexus.voice
        own = self.nexus.settings.current.voice.speaker
        self.nexus.settings.update({"voice": {"speaker": "rigel"}})
        for line in lines:
            for _ in range(8):
                voice._sounds.clear()  # the same words give the same sound otherwise
                sound, rate = await voice.sound(line, "en")
                quiet = at_16k(sound, rate)
                # Without the silence a voice leaves around a sentence, so that its end is where the last word ends.
                loud = np.flatnonzero(np.abs(quiet) > 0.02 * float(np.abs(quiet).max()))
                quiet = quiet[loud[0] : loud[-1] + 1]
                self.lines[line] = quiet / max(1e-3, float(np.abs(quiet).max())) * 0.3
                still = np.zeros(RATE // 2, np.float32)
                heard = await voice.transcribe(np.concatenate([still, self.lines[line], still]))
                if words(heard.text) == words(line):
                    break
            else:
                pytest.fail(f"The voice that plays the person never said “{line}” clearly: “{heard.text}”")
        voice._sounds.clear()
        self.nexus.settings.update({"voice": {"speaker": own}})
        # What reading these sentences left in memory is given back: NEXUS starts as it does on a real morning.
        voice.release()

    def say(self, line: str, louder: float = 1.0) -> None:
        self.air.add(self.air.person, self.lines[line] * louder, 0.1)
        self.ends = self.air.at + int(0.1 * RATE) + len(self.lines[line])
        self.ended = time.monotonic() + 0.1 + len(self.lines[line]) / RATE

    def first_sound_after(self, moment: float, longer_than: float = 0.5) -> float:
        """Seconds from a moment to the next thing NEXUS says. Its chimes are shorter than any word."""
        return next(at for at, seconds in self.loudspeaker.began if at > moment and seconds > longer_than) - moment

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
    nexus.shell.attach(Told(found.told))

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
                        found.shown.append((time.monotonic(), event.data["said"]))

    await found.learn(
        *("Hey Jarvis.", "What is consuming my RAM?", "Open my downloads folder.", "Who are you?", "Go to sleep."),
        *("Hey Jarvis, open my downloads folder.", "Repeat that.", "Speak more slowly.", "Keep listening."),
        *("I told her we would come on Sunday.", "Switch to French.", "Stop everything you started."),
        *("Wake up Jarvis.", "Hey, wake up.", "Hey Jarvis, speak louder.", "Turn off."),
    )
    tasks = [asyncio.create_task(work) for work in (follow(), microphone.run(), nexus.assistant.run())]
    await asyncio.sleep(0.2)
    nexus.bus.publish(
        "settings.changed",
        nexus.settings.update({"voice": {"microphone": True, "wake_word": True, "claps": True}}),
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
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory is" in room.view.said, 20)
    await room.rests()

    # A second one, still without the name.
    room.say("Open my downloads folder.")
    await room.until("opening the folder", lambda: any(path.endswith("Downloads") for path in room.host.opened), 20)
    await room.rests()

    # It says its own name aloud, into its own microphone, and does not take that for a call.
    stops = room.loudspeaker.stopped
    room.say("Who are you?")
    await room.until("saying who it is", lambda: room.view.mode is Mode.SPEAKING and "NEXUS" in room.view.said, 20)
    await room.rests()
    assert room.loudspeaker.stopped == stops, "it interrupted itself"

    # And back to rest, with the microphone still open for the next call.
    await asyncio.sleep(1.2)
    room.say("Go to sleep.")
    await room.until("going back to rest", lambda: room.view.mode is Mode.SLEEPING, 20)
    assert room.view.microphone
    assert room.microphone.hear is not None


async def test_its_name_stops_it_in_the_middle_of_a_sentence(room: Room) -> None:
    """With headphones on, so that the microphone hears the person and not NEXUS.

    Nothing takes the voice of NEXUS out of what its microphone hears, and its name has to be heard over it. How
    often it is, by how loud that voice comes back, was measured with this detector on 48 calls each: always
    with headphones; 96 in 100 when it comes back a tenth as loud; 60 in 100 when it comes back half as loud and
    the person speaks twice as loud as that. `PROGRESS.md` says so under “Known limits”. This test used to say
    the name one second after the answer was shown, which was before its voice had begun.
    """
    room.loudspeaker.echo = 0.0
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    await room.rests()

    stops, sounds = room.loudspeaker.stopped, len(room.loudspeaker.began)
    room.say("What is consuming my RAM?")
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory is" in room.view.said, 20)
    await asyncio.sleep(0.3)  # an answer comes in pieces, and the first one is short
    began, seconds = room.loudspeaker.began[sounds]
    assert began + seconds - time.monotonic() > 1.5, "the name has to fall into the middle of a sentence"
    room.say("Hey Jarvis.")
    await room.until("being interrupted", lambda: room.loudspeaker.stopped > stops, 6)
    await room.until("listening after the interruption", lambda: room.view.mode in {Mode.LISTENING, Mode.HEARING}, 4)

    # It listens, and does not start the sentence again: the next order is taken.
    await room.rests()
    said = len(room.said)
    room.say("Open my downloads folder.")
    await room.until("opening the folder", lambda: any(path.endswith("Downloads") for path in room.host.opened), 20)
    await room.rests()
    assert not any("Memory is" in sentence for sentence in room.said[said:])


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
    voice = lambda: room.nexus.settings.current.voice  # noqa: E731
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    await room.rests()

    room.say("What is consuming my RAM?")
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory is" in room.view.said, 20)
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


async def made_ahead(room: Room) -> None:
    """As after a normal start: the answers to a call were made as sound before anybody called."""
    await room.until(
        "resting with the microphone open", lambda: room.view.mode is Mode.SLEEPING and room.view.microphone
    )
    await room.until("the answers to a call being made", lambda: bool(room.nexus.voice._sounds), 30)
    making = room.nexus.assistant._making
    assert making is not None
    await making


async def test_called_again_in_an_open_conversation_it_shows_itself_and_answers_again(
    room: Room, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """What Walid met with 0.2.0. NEXUS listens on after the first call, so a second call found it awake: no
    window came, nothing was said, and it looked deaf. The words of an answer also stood on the screen for a
    second or two before its voice began. With 0.6 “Wake up Jarvis” did nothing, and “turn off” left the window.
    """
    monkeypatch.setattr("nexus.voice.assistant._OPEN", 8.0)  # it rests after 45 s of silence, and a test need not
    await made_ahead(room)
    summons = lambda: room.told.count("summon")  # noqa: E731

    # The first call of the day: the window at once, and its voice within a second of the name.
    room.say("Hey Jarvis.")
    await room.until("waking to its name", lambda: room.view.mode in AWAKE, 8)
    assert summons() == 1
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    first = room.first_sound_after(room.ended)
    assert "Walid" in room.view.said
    await room.rests()

    room.say("What is consuming my RAM?")
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory is" in room.view.said, 20)
    answer = room.first_sound_after(room.ended)
    await room.rests()

    # After an answer it listens on, and whoever calls it then sees it and is answered.
    shown, said = summons(), len(room.said)
    await asyncio.sleep(3)
    assert room.view.mode is Mode.LISTENING

    for call in ("Hey Jarvis.", "Wake up Jarvis.", "Hey, wake up."):
        room.say(call)
        await room.until(
            f"answering “{call}”", lambda said=said: len(room.said) > said and room.view.mode is Mode.SPEAKING, 12
        )
        assert summons() > shown, f"no window came for “{call}”"
        assert "Walid" in room.said[-1], f"“{call}” was answered with “{room.said[-1]}”"
        again = room.first_sound_after(room.ended)
        shown, said = summons(), len(room.said)
        await room.rests()
    assert not any("know what to do" in sentence for sentence in room.said), room.said

    # Every sentence was shown when its sound began, and not while the voice was still being made.
    ahead = [min(abs(at - began) for began, _ in room.loudspeaker.began) for at, _ in room.shown]
    assert max(ahead) < 0.1, f"words were on the screen {max(ahead):.2f} s away from their sound"

    # Nobody says anything more: it rests by itself, and its small window goes.
    await room.until("resting by itself", lambda: room.view.mode is Mode.SLEEPING, 14)
    assert room.window == "dismiss"

    # Woken with the other phrase, and put away with every window it has.
    await asyncio.sleep(2)
    room.say("Wake up Jarvis.")
    await room.until("waking to the other phrase", lambda: room.view.mode in AWAKE, 8)
    assert (room.view.by, room.view.phrase, room.window) == ("phrase", "wake_up_jarvis", "summon")
    await room.until("greeting again", lambda: room.view.mode is Mode.SPEAKING, 8)
    await room.rests()
    room.say("Turn off.")
    await room.until("being put away", lambda: room.view.mode is Mode.SLEEPING, 20)
    assert room.window == "dismiss everything" and room.view.microphone

    with capsys.disabled():
        print(f"\n      its voice began {first:.2f} s after the end of the first “Hey Jarvis”, and {again:.2f} s after")
        print(f"      “Hey, wake up”; an answer began {answer:.2f} s after the end of the question, in this room")
    assert first < 1.2, "a call is answered at once: nothing has to be read for it"


def before_word(nexus: Nexus, line: Wave, word: str) -> tuple[Wave, Wave]:
    """A sentence in two, before one of its words, and with the melody of a sentence that goes on. The hearing says where
    the word begins."""
    with nexus.voice._hearing:
        ears = nexus.voice._load_ears()
        stream = ears._recogniser.create_stream()  # type: ignore[attr-defined]
        stream.accept_waveform(RATE, np.concatenate([line, np.zeros(RATE // 2, np.float32)]))
        ears._recogniser.decode_stream(stream)  # type: ignore[attr-defined]
    written = ""
    for token, at in zip(stream.result.tokens, stream.result.timestamps, strict=True):
        if token.startswith((" ", "▁")) and word.lower().startswith(token.strip(" ▁").lower()):
            cut = int((at - 0.04) * RATE)
            return line[:cut], line[cut:]
        written += token
    pytest.fail(f"“{word}” was not found in “{written}”")


async def test_who_looks_for_a_word_is_not_cut_off_and_is_heard_while_it_works(
    room: Room, capsys: pytest.CaptureFixture[str]
) -> None:
    """With 0.7 a pause of 0.6 s ended a sentence, and while NEXUS worked it heard nothing but its name."""
    await made_ahead(room)
    room.say("Hey Jarvis.")
    await room.until("greeting", lambda: room.view.mode is Mode.SPEAKING, 8)
    await room.rests()

    first, second = before_word(room.nexus, room.lines["What is consuming my RAM?"], "my")
    pause = 1.0
    room.air.add(room.air.person, first, 0.1)
    room.air.add(room.air.person, second, 0.1 + len(first) / RATE + pause)
    ended = time.monotonic() + 0.1 + (len(first) + len(second)) / RATE + pause
    await room.until("answering aloud", lambda: room.view.mode is Mode.SPEAKING and "Memory is" in room.view.said, 20)
    answer = room.first_sound_after(ended)
    await room.rests()
    chat = room.nexus.conversations.messages(room.view.conversation)
    asked = [line["text"] for line in chat if line["role"] == "user"]
    assert len(asked) == 1 and "consuming my ram" in asked[0].lower(), asked

    # A task that takes a while. The next order needs no name, and is carried out before the task is over.
    from tests.fakes import ScriptedModel

    model = ScriptedModel("The task is over.")
    model.slow = 9.0
    room.nexus.mind.model = model
    room.nexus.settings.update({"trust": "full"})
    working = asyncio.create_task(room.nexus.assistant._order("write a poem about the sea", None))
    room.nexus.assistant._turn = working
    room.nexus.assistant._change(Mode.THINKING)
    await asyncio.sleep(4)
    room.say("Open my downloads folder.")
    await room.until("opening the folder", lambda: any(path.endswith("Downloads") for path in room.host.opened), 20)
    assert not any("task is over" in said for said in room.said), "it did both, one after the other"
    await room.until("telling the end of the task", lambda: "task is over" in room.view.said, 20)
    with capsys.disabled():
        print(
            f"\n      a sentence with a pause of {pause} s was heard as one; its answer began {answer:.2f} s after its end"
        )


async def test_a_word_said_in_one_breath_with_the_name_is_obeyed(room: Room) -> None:
    """“Hey Jarvis, speak louder” is over before NEXUS has decided whether anything follows its name."""
    await made_ahead(room)
    before = room.nexus.settings.current.voice.volume
    room.say("Hey Jarvis, speak louder.")
    await room.until("speaking louder", lambda: room.nexus.settings.current.voice.volume > before, 20)
    await room.rests()
    assert "louder" in room.said[-1]
