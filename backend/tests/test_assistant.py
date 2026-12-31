"""The voice loop from the first call to going back to sleep, with a pretend room and a clock the test moves."""

import asyncio
import json
import re
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.arabic import is_arabic
from nexus.domain.language.numbers import in_figures
from nexus.domain.language.types import Language
from nexus.infrastructure.sound import BLOCK, RATE, SoundError
from nexus.voice.assistant import (
    Assistant,
    Mode,
    back_to,
    envelope,
    levels,
    pieces,
    stands_alone,
    weighed,
    worth_reading,
)
from nexus.voice.claps import Pair
from nexus.voice.engine import Heard as Understood
from nexus.voice.engine import VoiceError, letters_at
from nexus.voice.recorder import Recorder, read
from nexus.voice.report import summary
from nexus.voice.wake import Heard, heads
from tests.fake_sound import FakeEcho, FakeLoudspeaker, FakeMicrophone

# The loudness of a block says what it is. FAR is somebody at the other end of the room, 12 dB below SPEECH, and OWN is
# the voice of NEXUS, come back, saying something like its name.
CALL, OWN, PERHAPS, CLAPS, SPEECH, FAR = 900, 800, 700, 500, 300, 75
RINGS = 20  # what a room still answers when nobody speaks any more
TALK = 600  # somebody says something that nobody calls NEXUS with


def block(kind: int, count: int = 1) -> np.ndarray:
    return np.full(BLOCK * count, kind, np.int16)


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Detector:
    """Hears a phrase, or claps, in a block of the agreed loudness."""

    def __init__(self, kind: int) -> None:
        self.kind = kind
        self.missed: Any = None

    def forget(self) -> None: ...

    def hear(self, sound: np.ndarray) -> Any:
        loud = int(np.abs(sound).max(initial=0))
        if self.kind == CALL and loud == PERHAPS:
            return Heard("hey_jarvis", 0.4, sure=False)
        if self.kind == CALL and loud in {CALL, OWN}:
            return Heard("hey_jarvis", 0.97)
        return loud == self.kind or None


class FakeSession:
    """Speech is a block of the agreed loudness. An utterance ends after `patience` blocks without one.

    What follows it is a long silence at once, unless the test counts the seconds itself (`counts`)."""

    def __init__(self, patience: int = 1, counts: bool = False) -> None:
        self.speech, self.said = False, []
        self.talking, self.after, self.quiet, self.rings = False, 0.0, 0.0, False
        self._patience, self._still, self._counts = patience, 0, counts

    def mark(self) -> None:
        self.after = 0.0

    def feed(self, data: bytes) -> tuple[bool | None, list[np.ndarray]]:
        sound = np.frombuffer(data, np.int16)
        voice = int(np.abs(sound).max()) in {SPEECH, FAR}
        # The room answers for a while, and the detector of speech goes on taking that for speech.
        self.rings = int(np.abs(sound).max()) == RINGS
        voice = voice or self.rings
        if voice:
            self.said.append(sound.astype(np.float32))
        self._still = 0 if voice else self._still + 1
        # The impatient detector lets go a quarter of a second after the last word, the patient one later.
        self.talking = voice or (self.talking and self._still <= 3)
        self.after += BLOCK / RATE if self.talking and not self.rings else 0.0
        self.talking = self.talking and (voice or self._still < self._patience)
        self.quiet = self._still * BLOCK / RATE if self._counts or self._still < self._patience else 60.0
        speech = voice or (self.speech and self._still < self._patience)
        change, self.speech = (speech if speech != self.speech else None), speech
        return change, self.flush() if change is False else []

    def flush(self) -> list[np.ndarray]:
        said, self.said = self.said, []
        return [np.concatenate(said)] if said else []

    def lately(self, seconds: float) -> np.ndarray:
        return np.zeros(int(seconds * RATE), np.float32)


class FakeOwner:
    """The voice NEXUS belongs to. How much a voice is `like` it is said by the test."""

    def __init__(self) -> None:
        self.known, self.like, self.problem = False, 1.0, ""

    async def get(self) -> str:
        return self.problem

    def sentences(self, language: str) -> tuple[str, ...]:
        return ("Hey Jarvis, one.", "Wake up Jarvis, two.", "Hey Jarvis, three.")

    def study(self, sound: np.ndarray, named: bool, before: list[Any]) -> tuple[Any, str]:
        return (np.ones(4), "") if named else (None, "Once more, please.")

    def keep(self, prints: list[Any]) -> None:
        assert len(prints) == 3
        self.known = True

    def forget(self) -> None:
        self.known = False

    def alike(self, sound: np.ndarray) -> float | None:
        return self.like if self.known else None


class FakeEngine:
    def __init__(self) -> None:
        self.owner = FakeOwner()
        self.next: list[str] = []
        self.ears = self.voice = True
        self.spoken: list[str] = []
        self.prepared: list[str] = []
        self.released = self.warmed = self.fetched = 0
        # How long a second of sound takes to make, as it was measured so far.
        self.pace: float | None = None
        # By how much each open ear was helped.
        self.louder: list[float] = []
        # What each reading was told of the name that had just been called.
        self.named: list[str] = []
        # How many silent blocks end an utterance. A real detector waits half a second.
        self.patience = 1
        # How the ends of the next sentences sound: 1.0 is a voice that has clearly finished.
        self.endings: list[float] = []
        # Whether the silence after a sentence is as long as the test makes it.
        self.counts = False
        # How long a sentence takes to make, and the hearing to read, in real seconds.
        self.making = self.reading = 0.0
        # How long it is when it is said.
        self.seconds = 0.1
        # In how much of a room that is not quiet somebody speaks.
        self.speech = 1.0
        # Cleared, the hearing reads until a test lets it end.
        self.may_end = asyncio.Event()
        self.may_end.set()
        # What a word is put right to that was heard wrong.
        self.meant: dict[str, str] = {}

    def status(self) -> dict[str, Any]:
        return {"available": True, "ears": self.ears, "voice": self.voice}

    def session(self, mode: str, louder: float = 1.0) -> FakeSession:
        self.louder.append(louder)
        return FakeSession(self.patience, self.counts)

    def voiced(self, sound: np.ndarray, seconds: float) -> float:
        return self.speech

    def warm(self) -> None:
        self.warmed += 1

    def release(self) -> None:
        self.released += 1

    def fetch(self) -> None:
        self.fetched += 1

    async def transcribe(self, samples: np.ndarray, name: str = "") -> Understood:
        self.named.append(name)
        await asyncio.sleep(self.reading)
        await self.may_end.wait()
        said = self.next.pop(0) if self.next else ""
        return Understood(self.meant.get(said, said), "ary" if is_arabic(said) else "en", len(samples) / RATE, said)

    async def ending(self, samples: np.ndarray) -> float | None:
        return self.endings.pop(0) if self.endings else 1.0

    async def sound(self, text: str, language: str) -> tuple[np.ndarray, int]:
        await asyncio.sleep(self.making)
        self.spoken.append(text)
        return np.zeros(int(RATE * self.seconds), np.float32), RATE

    async def say(self, text: str, language: str) -> AsyncIterator[tuple[np.ndarray, int]]:
        yield await self.sound(text, language)

    def room(self, language: str) -> int:
        return letters_at(self.pace)

    async def prepare(self, text: str, language: str) -> None:
        self.prepared.append(text)

    def ready(self, text: str, language: str) -> bool:
        return text in self.prepared

    def who(self, language: str) -> str:
        return "atlas"


class Lines:
    """What the desktop window is told."""

    def __init__(self) -> None:
        self.told: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Callable[..., None]:
        return lambda *values: self.told.append({"do": name, "values": values})

    def did(self, name: str) -> list[Any]:
        return [line["values"] for line in self.told if line["do"] == name]


class Room:
    def __init__(self, nexus: Nexus) -> None:
        self.nexus, self.clock = nexus, Clock()
        # What Windows was asked for: the fast cores, or to decide by itself. And whether there is a lot of memory.
        self.paces: list[bool] = []
        self.plenty = False
        self.microphone, self.loudspeaker, self.engine, self.shell = (
            FakeMicrophone(),
            FakeLoudspeaker(),
            FakeEngine(),
            Lines(),
        )
        self.listener, self.claps = Detector(CALL), Detector(CLAPS)
        self.engine.reads, self.engine.begun = nexus.operator.reads, nexus.operator.begun
        self.assistant = Assistant(
            nexus.bus,
            nexus.settings,
            self.engine,  # type: ignore[arg-type]
            nexus.operator,
            nexus.runner,
            self.shell,  # type: ignore[arg-type]
            self.microphone,
            self.loudspeaker,
            lambda voice, phrases, claps: (self.listener if phrases else None, self.claps if claps else None),
            self.clock,
            echo=FakeEcho(self.loudspeaker, OWN),  # type: ignore[arg-type]
            pace=self.paces.append,
            room=lambda: self.plenty,
        )
        # This microphone gives sound only when a test says so. A real one that went silent would be lost.
        self.assistant._silent = float("inf")

    @property
    def mode(self) -> Mode:
        return self.assistant.view.mode

    async def set(self, **voice: Any) -> None:
        self.nexus.bus.publish("settings.changed", self.nexus.settings.update({"voice": voice}))
        await self.settle()

    async def settle(self) -> None:
        for _ in range(12):
            await asyncio.sleep(0.004)

    async def hear(self, *kinds: int) -> None:
        """One block after the other, 80 ms apart on the clock of the test. Each is done with before the next one comes, on
        a busy machine too: the assistant waits for a block again."""
        blocks = self.assistant._blocks
        for kind in kinds:
            self.clock.now += BLOCK / RATE
            await self.microphone.say(block(kind))
            for _ in range(1000):
                if blocks.empty() and blocks._getters:  # type: ignore[attr-defined]
                    break
                await asyncio.sleep(0.001)
            await asyncio.sleep(0.004)

    async def quiet(self, seconds: float) -> None:
        await self.hear(*[0] * round(seconds * RATE / BLOCK))

    async def until(self, *modes: Mode) -> None:
        async with asyncio.timeout(5):
            while self.mode not in modes:
                await asyncio.sleep(0.005)

    async def ask(self, text: str, kind: int = SPEECH) -> None:
        """Say something and wait for the answer to end. A NEXUS that rests hears nothing of it."""
        if self.mode is not Mode.SLEEPING:
            await self.until(Mode.LISTENING)  # a person waits for NEXUS to finish its sentence
        self.engine.next.append(text)
        await self.quiet(0.5)  # the room is still full of the last answer
        resting = self.mode is Mode.SLEEPING
        await self.hear(kind, kind, kind, 0)
        if resting:
            await self.settle()
            self.engine.next.remove(text)
            return
        await self.answered()

    async def answered(self) -> None:
        """Everything that was said has been read, and what NEXUS does about it is done."""
        async with asyncio.timeout(30):  # stopping a program takes Windows a few seconds
            while self.engine.next or self.assistant._sentence or not self.idle:
                await asyncio.sleep(0.005)
        await self.settle()

    @property
    def idle(self) -> bool:
        turn = self.assistant._turn
        return turn is None or turn.done()


@pytest.fixture
async def room(nexus: Nexus) -> AsyncIterator[Room]:
    room = Room(nexus)
    running = asyncio.create_task(room.assistant.run())
    await room.settle()
    yield room
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)


async def awake(room: Room) -> Room:
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    return room


async def test_nothing_opens_the_microphone_until_the_user_turns_it_on(room: Room) -> None:
    assert room.mode is Mode.OFF
    await room.set(wake_word=True, claps=True)
    assert (room.mode, room.microphone.opened) == (Mode.OFF, 0)
    await room.set(microphone=True)
    assert (room.mode, room.microphone.opened) == (Mode.SLEEPING, 1)
    await room.set(microphone=False)
    assert room.mode is Mode.OFF
    assert room.microphone.hear is None


async def test_a_call_shows_the_interface_greets_and_listens(room: Room) -> None:
    room.nexus.settings.update({"interface": {"name": "Walid"}})
    await room.set(microphone=True, wake_word=True)
    await room.quiet(3)
    assert room.mode is Mode.SLEEPING, "a quiet room wakes nobody"
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING
    assert room.shell.did("summon") == [("overlay",)], "the window, at once"
    assert not room.loudspeaker.played, "and a quiet room: the next word of the user may follow the name"
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    assert "Walid" in " ".join(room.engine.spoken)
    assert len(room.loudspeaker.played) == 1, "its voice is the answer, and it was ready"
    assert room.engine.warmed == 1, "the large models are read while NEXUS greets"


async def test_a_call_that_no_voice_will_answer_is_met_with_a_chime_at_once(room: Room) -> None:
    await room.set(microphone=True, wake_word=True, greeting=False)
    await room.hear(CALL)
    assert len(room.loudspeaker.played) == 1
    await room.assistant.sleep()
    await room.set(greeting=True, speak=False)
    room.clock.now += 60
    played = len(room.loudspeaker.played)
    await room.hear(CALL)
    assert len(room.loudspeaker.played) == played + 1


async def test_a_voice_that_needs_a_moment_sends_a_chime_ahead(room: Room) -> None:
    """Right after NEXUS starts, or with a new name, the answer to a call is not made yet. Silence would look deaf."""
    await room.set(microphone=True, wake_word=True)
    room.engine.prepared.clear()
    room.engine.making = 0.2
    await room.hear(CALL)
    await room.quiet(0.7)
    assert room.mode is Mode.THINKING
    assert len(room.loudspeaker.played) == 1, "the chime, while the words are made"
    async with asyncio.timeout(3):
        while len(room.loudspeaker.played) < 2:
            await asyncio.sleep(0.005)
    await room.until(Mode.LISTENING)
    assert first_greeting(room.engine.spoken)


@pytest.mark.parametrize("tail", ["Jarvis.", "vis.", "Harvest", ""])
async def test_the_end_of_its_own_name_is_no_reason_to_stay_silent(room: Room, tail: str) -> None:
    """The last syllables of “hey Jarvis” reach the hearing as speech. That is a call, not an order: it greets."""
    room.nexus.settings.update({"interface": {"name": "Walid"}})
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append(tail)
    await room.hear(CALL, SPEECH, SPEECH, 0)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    assert any("Walid" in text for text in room.engine.spoken), room.engine.spoken
    assert room.assistant.view.conversation is None, "nothing was asked, so nothing was answered"


async def test_a_short_order_right_after_the_call_is_still_an_order(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("open Chrome")
    await room.hear(CALL, SPEECH, SPEECH, 0)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    assert room.nexus.box.host.opened == ["google chrome"]
    assert not any("need" in text for text in room.engine.spoken)


async def test_an_order_right_after_the_call_is_not_answered_with_a_greeting(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("hey Jarvis, why is my computer slow?")
    await room.hear(CALL, 0, SPEECH, SPEECH, SPEECH, 0)
    await room.until(Mode.LISTENING)
    said = [row["text"] for row in room.nexus.conversations.messages(room.assistant.view.conversation or "")]
    assert said[0] == "why is my computer slow"
    assert not any("need" in text for text in room.engine.spoken[:1]), "no “What do you need?”"


async def test_who_speaks_darija_is_answered_in_darija_when_calling(room: Room) -> None:
    """It answered “Yes?”, because nothing had been heard yet that would tell it the language."""
    await room.set(hears="darija")
    await awake(room)
    said = " ".join(room.engine.spoken)
    assert re.search(r"Chno khassek|N3am|Salam|lkhir", said), said
    room.nexus.settings.update({"interface": {"reply_in": "fr"}})
    await room.assistant.sleep()
    room.clock.now += 5
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    assert re.search(r"Oui|écoute|besoin|Bonjour|Bonsoir", room.engine.spoken[-1]), "a language that was chosen wins"


async def test_the_hearing_is_told_the_name_that_was_just_called_and_only_then(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("Jarvis, open Chrome")
    await room.hear(CALL, SPEECH, SPEECH, 0)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    await room.ask("how much RAM is free?")
    assert room.engine.named[0] == "Jarvis" and room.engine.named[-1] == ""


@pytest.mark.parametrize(
    ("said", "mode"),
    [
        ("سير تنعس", Mode.SLEEPING),
        ("سير نعس", Mode.SLEEPING),
        ("جارفيس، سير تنعس", Mode.SLEEPING),
        ("طفي", Mode.SLEEPING),
        ("سكت", Mode.LISTENING),
        ("حبس", Mode.LISTENING),
    ],
)
async def test_the_words_for_nexus_itself_are_obeyed_in_arabic_letters(room: Room, said: str, mode: Mode) -> None:
    await room.set(hears="darija")
    await awake(room)
    spoken = len(room.engine.spoken)
    await room.ask(said)
    assert room.mode is mode and room.nexus.plans.recent() == []
    if mode is Mode.LISTENING:
        assert len(room.engine.spoken) == spoken, "told to be quiet, it says nothing more"


async def test_an_order_in_darija_is_carried_out_and_answered_in_darija(room: Room) -> None:
    await room.set(hears="darija")
    await awake(room)
    await room.ask("حل ليا Chrome")
    assert room.nexus.box.host.opened == ["google chrome"]
    assert "me7loul" in room.engine.spoken[-1]


async def test_the_conversation_goes_on_without_the_wake_phrase(room: Room) -> None:
    await awake(room)
    await room.ask("why is my computer slow?")
    first = room.assistant.view.conversation
    assert room.mode is Mode.LISTENING
    await room.ask("how much RAM is free?")
    assert room.assistant.view.conversation == first
    asked = [m["text"] for m in room.nexus.conversations.messages(first or "") if m["role"] == "user"]
    assert asked == ["why is my computer slow?", "how much RAM is free?"]
    room.clock.now += 46
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING, "and rests when nobody speaks any more"
    assert room.shell.did("dismiss") == [(False, False)], "the large window stays, and so does a small one in use"


async def test_a_call_goes_on_where_the_talk_was_and_begins_a_new_one_after_half_a_day(room: Room) -> None:
    """What was typed a moment ago is what “and tomorrow?” is about, and so is what was said before NEXUS was started
    again. Each call began a talk of its own, in which nothing had been said yet."""
    typed = await room.nexus.operator.submit("why is my computer slow?", None)
    await room.nexus.operator.wait()
    await awake(room)
    await room.ask("how much RAM is free?")
    assert room.assistant.view.conversation == typed.conversation
    assert asked(room) == ["why is my computer slow?", "how much RAM is free?"]
    # It is the store that knows where the talk was, and not the voice: so it is the same after a new start.
    assert room.nexus.operator.thread(12 * 3600) == typed.conversation
    assert room.nexus.operator.thread(0) is None, "what was said longer ago than that is another talk"


def asked(room: Room) -> list[str]:
    chat = room.assistant.view.conversation or ""
    return [message["text"] for message in room.nexus.conversations.messages(chat) if message["role"] == "user"]


async def test_after_an_answer_it_listens_for_a_while_and_then_waits_for_its_name(room: Room) -> None:
    """A conversation has pauses, and who thinks for half a minute need not call again: eight seconds were too few.
    One call does not open the microphone for the rest of the day either."""
    await awake(room)
    assert not room.assistant.view.staying
    await room.ask("how much RAM is free?")
    room.clock.now += 40
    await room.quiet(1)
    assert room.mode is Mode.LISTENING, "no name is needed for what comes next"
    room.clock.now += 5
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING
    await room.ask("how much RAM is free?")
    assert (room.mode, asked(room)) == (Mode.SLEEPING, ["how much RAM is free?"]), "and what is said now is not heard"


async def test_what_is_said_first_after_a_call_is_for_nexus_whatever_it_is(room: Room) -> None:
    await awake(room)
    spoken = len(room.engine.spoken)
    await room.ask("I told her we would come on Sunday")
    assert room.engine.spoken[spoken:] == ["I did not get that."], "a few words, and not what was heard said back"
    assert asked(room) == ["I told her we would come on Sunday"]


async def test_what_is_said_in_the_room_after_an_answer_is_not_answered(room: Room) -> None:
    """NEXUS has just spoken, and somebody goes on talking: to somebody else, or it is the television.

    Whatever was said in those seconds used to be taken for NEXUS. It answered people who had not spoken to it,
    and every answer opened the next such seconds.
    """
    await awake(room)
    await room.ask("how much RAM is free?")
    spoken, shown, windows = len(room.engine.spoken), room.assistant.view.heard, summons(room)
    room.clock.now += 3
    await room.ask("I told her we would come on Sunday")
    assert room.mode is Mode.LISTENING
    assert len(room.engine.spoken) == spoken, "nothing is answered"
    assert (room.assistant.view.heard, summons(room)) == (shown, windows), "nothing of it is shown"
    assert asked(room) == ["how much RAM is free?"], "and nothing of it is kept"
    room.clock.now += 42
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING, "it did not make the conversation longer either"


async def test_its_own_sentence_come_back_through_the_room_is_not_an_order(room: Room) -> None:
    """What is left of its own voice may still be read as words, while the room rings. What begins later is not that:
    somebody may well say the same words as NEXUS, and is answered."""
    await awake(room)
    await room.ask("how much RAM is free?")
    said, spoken = room.engine.spoken[-1], len(room.engine.spoken)
    await room.ask(f"Jarvis {said.lower()}")
    assert len(room.engine.spoken) == spoken and asked(room) == ["how much RAM is free?"]
    room.clock.now += 1
    await room.ask(f"Jarvis {said.lower()}")
    assert len(room.engine.spoken) > spoken


@pytest.mark.parametrize("said", ["why is my computer slow?", "Jarvis, what is that again?", "Stop talking."])
async def test_an_order_its_name_or_a_word_for_nexus_keeps_the_conversation_going(room: Room, said: str) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    spoken = len(room.engine.spoken)
    room.clock.now += 5
    await room.ask(said)
    assert (len(room.engine.spoken) > spoken) == (said != "Stop talking."), "be quiet is answered with silence"
    room.clock.now += 5
    await room.quiet(0.5)
    assert room.mode is Mode.LISTENING, "what was said to NEXUS keeps the conversation going"


async def test_told_to_keep_listening_it_does_so_for_minutes(room: Room) -> None:
    await awake(room)
    await room.ask("Keep listening.")
    assert room.assistant.view.staying, "and the window shows that it does"
    room.clock.now += 200
    await room.quiet(0.5)
    assert room.mode is Mode.LISTENING
    await room.ask("how much RAM is free?")
    assert asked(room) == ["how much RAM is free?"], "without its name"
    spoken, windows = len(room.engine.spoken), summons(room)
    await room.ask("I told her we would come on Sunday")
    await room.ask("how much RAM is free?", FAR)
    await room.ask("yes", FAR)
    assert (len(room.engine.spoken), summons(room), len(asked(room))) == (spoken, windows, 1), "the room is not NEXUS"
    room.clock.now += 280
    await room.quiet(0.5)
    assert room.mode is Mode.LISTENING
    room.clock.now += 30
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING
    room.clock.now += 5
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    assert not room.assistant.view.staying, "it was said for that conversation, not for every one"


async def test_repeat_that_says_the_last_answer_again(room: Room) -> None:
    await awake(room)
    await room.ask("Repeat that.")
    assert room.engine.spoken[-1] == "I haven't said anything yet."
    start = len(room.engine.spoken)
    await room.ask("how much RAM is free?")
    answer = room.engine.spoken[start:]
    await room.ask("Repeat that.")
    assert answer and room.engine.spoken[start + len(answer) :] == answer
    assert asked(room) == ["how much RAM is free?"], "it is said to NEXUS, not an order for the computer"


async def test_it_speaks_louder_more_slowly_and_in_french_when_asked(room: Room) -> None:
    await awake(room)
    voice = lambda: room.nexus.settings.current.voice  # noqa: E731
    await room.ask("Speak louder.")
    assert voice().volume == 1.0
    await room.ask("Speak louder, please.")
    assert "as loud as I get" in " ".join(room.engine.spoken[-2:])
    await room.ask("Lower your voice.")
    assert voice().volume == 0.85
    await room.ask("Speak more slowly.")
    assert voice().speed == 0.85
    await room.ask("Speak faster.")
    assert voice().speed == 1.0
    await room.ask("Switch to French.")
    assert room.nexus.settings.current.interface.reply_in == "fr"
    assert room.engine.spoken[-1] == "D'accord, je réponds en français."
    await room.ask("how much RAM is free?")
    assert room.assistant.view.language == "fr"
    await room.ask("Answer in my language.")
    assert room.nexus.settings.current.interface.reply_in == "auto"
    assert not room.nexus.conversations.messages(room.assistant.view.conversation or "")[-1]["text"].startswith(
        "Answer"
    )


async def test_what_are_you_doing(room: Room, shop: str) -> None:
    await awake(room)
    await room.ask("What are you doing?")
    assert "Nothing at the moment" in " ".join(room.engine.spoken[-2:])
    room.engine.next.append("start the backend of shop")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    await room.ask("What are you doing?")
    assert "waiting for your answer" in " ".join(room.engine.spoken[-2:])
    await room.nexus.runner.stop_everything()


async def test_stop_everything_is_the_emergency_stop(room: Room, shop: str) -> None:
    await awake(room)
    await room.ask("Stop everything you started.")
    assert room.engine.spoken[-1] == "Nothing was running."
    room.engine.next.append("start the backend of shop")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    await room.ask("Yes, go ahead.")
    async with asyncio.timeout(20):
        while room.nexus.operator.busy:
            await asyncio.sleep(0.05)
    assert [run.view().state for run in room.nexus.supervisor.runs] == ["running"]
    await room.ask("Stop everything you started.")
    assert "Programs stopped: 1." in " ".join(room.engine.spoken[-3:]), room.engine.spoken
    assert not [run for run in room.nexus.supervisor.runs if run.alive]


async def test_the_emergency_stop_needs_no_name_while_it_stays(room: Room) -> None:
    await awake(room)
    await room.ask("Keep listening.")
    room.clock.now += 60
    await room.quiet(0.5)
    await room.ask("Stop everything you started.")
    assert room.engine.spoken[-1] == "Nothing was running."


async def test_a_second_call_right_after_the_first_is_not_heard(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING
    await room.assistant.sleep()
    await room.hear(CALL)
    assert room.mode is Mode.SLEEPING, "an echo of the first call, or the television saying it again"
    room.clock.now += 10
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING


async def test_go_to_sleep(room: Room) -> None:
    await awake(room)
    await room.ask("Go to sleep.")
    assert room.mode is Mode.SLEEPING
    assert not room.nexus.conversations.recent(), "it is said to NEXUS, not an order for the computer"


@pytest.mark.parametrize(
    "said", ["Okay, go to sleep.", "You can go to sleep now.", "Good to sleep.", "Wakha, sir tn3ess."]
)
async def test_go_to_sleep_is_obeyed_however_it_is_said(room: Room, said: str) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    # It is said at the end of the day, softly, on the way out, and long after the last order.
    room.assistant._level = 0.0
    room.assistant._meant_until = 0.0
    await room.ask(said)
    assert room.mode is Mode.SLEEPING


async def test_what_is_said_to_somebody_else_in_the_room_does_not_send_it_to_sleep(room: Room) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    room.assistant._level, room.assistant._meant_until = 0.0, 0.0
    for said in ("Safi.", "That's it.", "C'est bon."):
        await room.ask(said)
        assert room.mode is Mode.LISTENING, said


async def test_a_model_that_is_told_good_night_in_other_words_ends_the_talk_after_its_answer(room: Room) -> None:
    from tests.fakes import ScriptedModel

    room.nexus.mind.model = ScriptedModel([("nexus.rest", {})], "Good night, sir.")
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    await room.ask("I think that will do for tonight, would you leave me now")
    assert "Good night, sir." in room.engine.spoken[-1]
    await room.until(Mode.SLEEPING)
    assert room.shell.did("dismiss") == [(False, True)]
    # Called again, it listens on after an answer as it always does.
    room.clock.now += 60
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.ask("how much RAM is free?")
    assert room.mode is Mode.LISTENING


async def test_mute_closes_the_microphone_until_a_hand_opens_it(room: Room) -> None:
    await awake(room)
    await room.ask("Mute the microphone.")
    await room.until(Mode.OFF)
    assert not room.nexus.settings.current.voice.microphone
    assert room.microphone.hear is None
    with pytest.raises(Exception, match="microphone is off"):
        await room.assistant.wake("button")


async def test_off_means_off_even_while_it_is_waking(room: Room) -> None:
    """Woken, NEXUS looks once more at the second before its name. Turned off meanwhile, it must stay off."""

    class Slow(FakeSession):
        def feed(self, data: bytes) -> tuple[bool | None, list[np.ndarray]]:
            time.sleep(0.05)
            return super().feed(data)

    room.engine.session = lambda mode, louder=1.0: Slow()  # type: ignore[method-assign]
    await room.set(microphone=True, wake_word=True)
    await room.hear(0, 0, SPEECH, SPEECH)  # somebody is talking,
    assert room.microphone.hear
    room.microphone.hear(block(CALL))  # calls NEXUS,
    await room.until(Mode.LISTENING)
    # and turns the microphone off at once, while the last second is still being looked at.
    room.nexus.bus.publish("settings.changed", room.nexus.settings.update({"voice": {"microphone": False}}))
    await asyncio.sleep(1.0)
    assert (room.mode, room.assistant.view.microphone, room.microphone.hear) == (Mode.OFF, False, None)
    assert not room.assistant._recent and room.assistant._blocks.empty(), "no sound is kept once it is off"
    await room.set(microphone=True)
    assert room.mode is Mode.SLEEPING, "and it opens again when it is turned on"


async def test_the_chosen_microphone_is_the_one_that_listens(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    assert room.microphone.opened == 1
    await room.set(device="Desk microphone")
    assert (room.microphone.opened, room.mode) == (2, Mode.SLEEPING), "the other one is opened at once"
    await room.set(speed=1.2)
    assert room.microphone.opened == 2, "and not for a change that has nothing to do with it"


async def test_a_microphone_that_goes_silent_is_opened_again(room: Room) -> None:
    """After the computer slept, a microphone can stay open and deliver nothing. Nobody would notice."""
    await room.set(microphone=True, wake_word=True)
    room.assistant._silent = 0.2
    await room.until(Mode.ERROR)
    assert "stopped giving sound" in room.assistant.view.problem
    assert room.microphone.hear is None
    room.assistant._silent = 60
    room.clock.now += 6
    await room.until(Mode.SLEEPING)
    assert room.microphone.opened == 2


async def speaking(room: Room, takes: float = 30) -> None:
    """NEXUS in the middle of an answer that would go on for half a minute."""
    await awake(room)
    room.loudspeaker.takes = takes
    room.engine.next.append("why is my computer slow?")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.settle()


async def over_it(room: Room, *words: str) -> None:
    """What was said is read, and NEXUS makes up its mind. It takes as long as it does to say."""
    room.engine.next += words
    await room.hear(*[SPEECH] * (12 + 3 * len(" ".join(words).split())), 0)
    await room.settle()


async def test_its_name_stops_it_while_it_speaks(room: Room) -> None:
    await speaking(room)
    await room.hear(0, CALL)
    assert room.mode is Mode.LISTENING
    assert room.loudspeaker.stopped


async def test_its_name_over_its_voice_is_a_word_of_the_sentence_it_stands_in(room: Room) -> None:
    """It has stopped for whoever speaks before their name for it is over. Nothing they say is lost."""
    await speaking(room)
    room.engine.next.append("Hey Jarvis, open Chrome")
    room.loudspeaker.takes = 0.0
    await room.hear(SPEECH, SPEECH, CALL, SPEECH, SPEECH, 0)
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]
    assert room.loudspeaker.stopped == 1


async def test_its_name_and_nothing_else_over_its_voice_is_not_greeted(room: Room) -> None:
    await speaking(room)
    spoken, windows = len(room.engine.spoken), summons(room)
    room.engine.next.append("Hey Jarvis.")
    await room.hear(SPEECH, SPEECH, CALL, 0)
    await room.settle()
    assert room.mode is Mode.LISTENING and not room.loudspeaker.playing
    assert len(room.engine.spoken) == spoken, "it is silent, and hears what is wanted instead"
    assert summons(room) >= windows
    room.loudspeaker.takes = 0.0
    await room.ask("that thing from yesterday")
    assert asked(room)[-1] == "that thing from yesterday", "the first thing after a call is for NEXUS"


async def test_its_own_voice_does_not_wake_it(room: Room) -> None:
    await speaking(room)
    await room.hear(OWN, 0, OWN)
    assert room.mode is Mode.SPEAKING, "the loudspeaker said it, nobody called"
    assert not room.loudspeaker.stopped


async def test_it_stops_for_whoever_speaks_before_it_knows_what_was_said(room: Room) -> None:
    await speaking(room)
    await room.hear(SPEECH)
    assert room.mode is Mode.HEARING
    assert room.loudspeaker.stopped == 1 and not room.loudspeaker.playing


@pytest.mark.parametrize("word", ["Stop.", "Habas.", "حبس", "Attends une seconde.", "Tais-toi !"])
async def test_a_word_that_ends_something_ends_the_answer(room: Room, word: str) -> None:
    await speaking(room)
    spoken = len(room.engine.spoken)
    await over_it(room, word)
    assert room.mode is Mode.LISTENING, "and it listens for what is wanted instead"
    room.loudspeaker.takes = 0.0
    await room.quiet(1)
    assert len(room.engine.spoken) == spoken and room.mode is Mode.LISTENING


async def test_the_first_word_of_its_own_sentence_does_not_send_it_to_rest(room: Room) -> None:
    """With real models in a room, “Nothing was running.” came back as “Nothing.”, and it went to rest in the middle."""
    await speaking(room)
    room.assistant._voiced.append((room.clock.now, in_figures("Nothing was running.")))
    await over_it(room, "Nothing.")
    assert room.mode is Mode.SPEAKING, "these were its own words"
    # Said by a person, the same word is not what any sentence of NEXUS begins with a while later.
    room.assistant._voiced.clear()
    await over_it(room, "Nothing.")
    assert room.mode is Mode.SLEEPING


async def test_safi_over_its_voice_ends_the_conversation(room: Room) -> None:
    await speaking(room)
    await over_it(room, "صافي")
    assert room.mode is Mode.SLEEPING


async def test_an_order_over_its_voice_is_carried_out(room: Room) -> None:
    await speaking(room)
    room.loudspeaker.takes = 0.0
    await over_it(room, "how much RAM is free?")
    await room.until(Mode.LISTENING)
    assert asked(room)[-1] == "how much RAM is free?"


async def test_what_was_not_said_to_it_does_not_cost_the_answer(room: Room) -> None:
    """Somebody in the room says something to somebody else. NEXUS stops for it, and goes on with its sentence."""
    await speaking(room)
    said, played = room.assistant.view.said, len(room.loudspeaker.played)
    room.clock.now += 1
    await over_it(room, "I told her we would come on Sunday")
    assert (room.mode, room.assistant.view.said) == (Mode.SPEAKING, said)
    assert len(room.loudspeaker.played) == played + 1 and room.loudspeaker.playing
    assert asked(room) == ["why is my computer slow?"], "nothing of it is kept"


async def test_a_television_stops_an_answer_once_at_most(room: Room) -> None:
    await speaking(room)
    await over_it(room, "and now the weather for the whole of the country")
    await over_it(room, "it will rain in the north until the evening")
    assert (room.mode, room.loudspeaker.stopped) == (Mode.SPEAKING, 1)
    # Nothing on this computer is a door, and a television asks questions all day.
    await over_it(room, "open the door and turn it off")
    await over_it(room, "and what do you think about that story?")
    assert (room.mode, room.loudspeaker.stopped) == (Mode.SPEAKING, 1)
    await over_it(room, "stop")
    assert room.mode is Mode.LISTENING and not room.loudspeaker.playing


async def its_own_words(room: Room) -> None:
    """It takes its own voice for somebody, falls silent, and finds out by the words. From now on it reads before it stops."""
    await over_it(room, room.assistant.view.said)
    assert (room.mode, room.assistant._went_on) == (Mode.SPEAKING, 1)


@pytest.mark.parametrize("said", ["open Chrome", "and what about my disk?"])
async def test_after_it_stopped_for_its_own_voice_it_still_hears_an_order_over_it(room: Room, said: str) -> None:
    """On a computer that played into its own microphone, “Type hello there” over its voice was passed over: for the rest of
    an answer only its name and a “stop” had reached it."""
    from tests.fakes import ScriptedModel

    await speaking(room)
    room.nexus.mind.model = ScriptedModel("Half of it is free.")
    await its_own_words(room)
    room.loudspeaker.takes = 0.0
    await over_it(room, said)
    await room.answered()
    assert asked(room)[-1] == said


async def test_who_begins_before_it_has_come_to_its_end_is_heard_from_the_first_word(room: Room) -> None:
    """People do not wait for the last word of an answer. What began over its voice was cut in two when that ended."""
    await speaking(room)
    await its_own_words(room)
    await room.hear(SPEECH, SPEECH, SPEECH)
    assert room.mode is Mode.SPEAKING
    room.loudspeaker.takes = 0.0
    room.loudspeaker.skip()
    await room.until(Mode.HEARING)
    heard: list[int] = []
    read = room.engine.transcribe

    async def transcribe(samples: np.ndarray, name: str = "") -> Understood:
        heard.append(len(samples) // BLOCK)
        return await read(samples, name)

    room.engine.transcribe = transcribe  # type: ignore[method-assign]
    room.engine.next.append("open Chrome")
    await room.hear(SPEECH, SPEECH, 0)
    await room.answered()
    assert heard == [5], "three blocks of it were said over its voice"
    assert room.nexus.box.host.opened == ["google chrome"]


async def test_an_order_that_ends_with_its_last_word_is_heard(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both in the same block of sound: the ear is looked at in a thread, and NEXUS falls silent meanwhile."""

    class Slow(FakeSession):
        def feed(self, data: bytes) -> tuple[bool | None, list[np.ndarray]]:
            change, finished = super().feed(data)
            if finished:
                room.assistant._loop.call_soon_threadsafe(room.loudspeaker.skip)
                time.sleep(0.2)
            return change, finished

    await speaking(room)
    await its_own_words(room)
    monkeypatch.setattr(room.engine, "session", lambda mode, louder=1.0: Slow())
    room.engine.next.append("open Chrome")
    await room.hear(*[SPEECH] * 8)
    room.loudspeaker.takes = 0.0
    await room.hear(0)
    await room.settle()
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]


async def test_what_is_read_after_its_last_word_counts_too(room: Room) -> None:
    """The hearing needs a moment. NEXUS had come to its end meanwhile, and the order was thrown away."""
    await speaking(room)
    await its_own_words(room)
    room.engine.may_end.clear()
    room.engine.next.append("open Chrome")
    await room.hear(*[SPEECH] * 8, 0)
    room.loudspeaker.takes = 0.0
    room.loudspeaker.skip()
    await room.until(Mode.LISTENING)
    room.engine.may_end.set()
    await room.settle()
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]


async def test_its_own_last_words_are_nobody(room: Room) -> None:
    """What was begun beside its voice was that voice. It listens on, as if nothing had been said."""
    await speaking(room)
    said = room.assistant.view.said
    await its_own_words(room)
    await room.hear(SPEECH, SPEECH)
    room.loudspeaker.takes = 0.0
    room.loudspeaker.skip()
    await room.until(Mode.HEARING)
    room.engine.next.append(said)
    await room.hear(SPEECH, 0)
    await room.settle()
    assert (room.mode, len(asked(room))) == (Mode.LISTENING, 1)


async def test_the_next_answer_stops_for_somebody_again(room: Room) -> None:
    await speaking(room)
    await over_it(room, "and now the weather for the whole of the country")
    room.loudspeaker.takes = 0.0
    await over_it(room, "stop")
    room.loudspeaker.takes = 30
    room.engine.next.append("how much RAM is free?")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.settle()
    await room.hear(SPEECH)
    assert room.mode is Mode.HEARING


async def test_a_knock_is_no_word_and_it_goes_on(room: Room) -> None:
    """Somebody was thought to speak, and the detector of speech hears nobody. What there was is read all the same."""
    await speaking(room)
    await room.hear(CLAPS)
    assert room.mode is Mode.HEARING
    await room.quiet(1.4)
    await room.settle()
    assert room.mode is Mode.SPEAKING and room.loudspeaker.playing


async def test_a_word_too_short_for_the_detector_of_speech_is_read_too(room: Room) -> None:
    await speaking(room)
    room.engine.next.append("Stop.")
    await room.hear(CLAPS)
    await room.quiet(1.4)
    await room.settle()
    assert room.mode is Mode.LISTENING


async def test_a_word_that_nobody_knows_leaves_it_silent(room: Room) -> None:
    """One word over a voice that speaks is a “stop”, also when the hearing wrote it as something else."""
    await speaking(room)
    await over_it(room, "Barca.")
    assert room.mode is Mode.LISTENING and not room.loudspeaker.playing


@pytest.mark.parametrize(
    ("said", "read"),
    [
        # On a computer that played into its own microphone it fell silent for this one.
        ("It is 12:44.", "It is twelve."),
        ("Il est 12 h 44.", "Il est douze heures quarante-quatre."),
        ("The memory is 73% full.", "Seventy-three percent full."),
        # It fell silent in the middle of a word, and took what it had said so far for a word of somebody else.
        ("Here is NEW YEAR MIX 2027.", "Here is an"),
        # Taken for an order, this one opened the folder a second time.
        ("Downloads is open.", "Download."),
        ("I opened Chrome.", "Open Chrome."),
        ("Turned on dark mode.", "Turn on dark mode."),
        ("It is in the cart.", "It it is."),
    ],
)
async def test_a_number_is_its_own_word_too(room: Room, said: str, read: str) -> None:
    await speaking(room)
    room.assistant._voiced.append((room.clock.now, in_figures(said)))
    await over_it(room, read)
    assert room.mode is Mode.SPEAKING, "these were its own words"


async def test_it_does_not_go_on_stopping_for_its_own_voice(room: Room) -> None:
    """A loudspeaker so poor that NEXUS takes itself for somebody. It is noticed by the words."""
    await speaking(room)
    for answer in range(2):
        await over_it(room, room.assistant.view.said)
        assert room.mode is Mode.SPEAKING, "these were its own words"
        room.loudspeaker.takes = 0.0
        await room.hear(CALL)
        await room.until(Mode.LISTENING)
        room.loudspeaker.takes = 30
        room.engine.next.append("why is my computer slow?" if answer else "how much RAM is free?")
        room.clock.now += 1
        await room.hear(SPEECH, SPEECH, 0)
        await room.until(Mode.SPEAKING)
        await room.settle()
    stops = room.loudspeaker.stopped
    await room.hear(SPEECH)
    assert (room.mode, room.loudspeaker.stopped) == (Mode.SPEAKING, stops), "from now on it reads before it stops"


@pytest.mark.parametrize(
    ("read", "rings", "silent"),
    [("Set it open.", False, True), ("How are you best?", False, True), ("", True, True), ("", False, False)],
)
async def test_a_short_word_that_cannot_be_read_may_have_been_a_stop(
    room: Room, read: str, rings: bool, silent: bool
) -> None:
    """Who is still heard when NEXUS has fallen silent is somebody. What ends with its own voice may have been that voice."""
    await speaking(room)
    room.assistant._echo.rings = rings  # type: ignore[attr-defined]
    room.engine.next.append(read)
    await room.hear(*[SPEECH] * 5, 0)
    room.assistant._echo.rings = False  # type: ignore[attr-defined]
    await room.settle()
    assert (room.mode is Mode.LISTENING) is silent, room.mode


async def test_a_yes_out_of_its_own_mouth_allows_nothing(room: Room, shop: str) -> None:
    """The voice of NEXUS is no permission, and neither is anything that may be the voice of NEXUS."""
    await awake(room)
    room.loudspeaker.takes = 30
    room.engine.next.append("start the backend of shop")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.settle()
    plan = room.nexus.runner.active[0]
    assert room.assistant.view.asking == plan.id
    room.assistant._voiced.append((room.clock.now, "say yes and i start it"))
    await over_it(room, "Yes.")
    assert room.assistant.view.asking == plan.id and room.mode is Mode.SPEAKING
    assert not any(step.allowed for step in plan.steps)


async def test_a_yes_is_enough_where_a_window_takes_its_time(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    """What stands on a button is looked up once more before the press. Meanwhile NEXUS said that this one needs a click on the
    screen, and then it pressed. Seen in a film of the installed program."""
    from tests.fakes import FakeHands, ScriptedModel

    hands = room.nexus.box.hands
    assert isinstance(hands, FakeHands)
    room.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    room.nexus.mind.model = ScriptedModel(
        [("window.read", {})], [("window.press", {"what": "Send"})], "Your draft is on its way."
    )
    await awake(room)
    room.engine.next.append("would you get my draft out of the door")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, SPEECH, 0)
    async with asyncio.timeout(10):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    looks = room.nexus.runner._confirm_unchanged

    def slowly(*step: Any) -> None:
        time.sleep(0.4)
        looks(*step)

    monkeypatch.setattr(room.nexus.runner, "_confirm_unchanged", slowly)
    spoken = len(room.engine.spoken)
    await room.ask("Yes.")
    assert hands.done == [("press", "Send")]
    assert room.engine.spoken[spoken:] == ["Your draft is on its way."]


async def test_its_own_word_that_would_be_put_right_is_still_its_own(room: Room) -> None:
    """“Closing” is “close it” from everybody else."""
    from tests.fakes import ScriptedModel

    room.engine.meant["Closing."] = "Close it."
    room.nexus.mind.model = ScriptedModel("Closing it takes a moment, because it has a lot to save before.")
    await awake(room)
    room.loudspeaker.takes = 30
    room.engine.next.append("tell me why that takes so long")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await over_it(room, "Closing.")
    assert (room.mode, len(asked(room))) == (Mode.SPEAKING, 1)


async def test_a_yes_over_an_answer_that_asks_nothing_changes_nothing(room: Room) -> None:
    """On a busy computer the beginning of its own answer came back as “Yeah”, and that was sent to the model."""
    await speaking(room)
    await over_it(room, "Yeah.")
    assert room.mode is Mode.SPEAKING and asked(room) == ["why is my computer slow?"]


async def test_a_yes_over_the_question_of_a_model_is_its_answer(room: Room) -> None:
    from tests.fakes import ScriptedModel

    room.nexus.mind.model = ScriptedModel("It is a long one. Shall I read all of it?", "Here it is.")
    await awake(room)
    room.loudspeaker.takes = 30
    room.engine.next.append("tell me about that letter from the bank")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await over_it(room, "Yes.")
    assert (room.mode, len(asked(room))) == (Mode.SPEAKING, 1), "it had only begun"
    room.loudspeaker.skip()
    async with asyncio.timeout(5):
        while not room.assistant.view.said.endswith("all of it?"):
            await asyncio.sleep(0.005)
    room.loudspeaker.takes = 0.0
    room.assistant._went_on = 0
    await over_it(room, "Yes.")
    await room.answered()
    assert asked(room)[-1] == "Yes." and room.engine.spoken[-1] == "Here it is."


async def the_question(room: Room) -> None:
    """NEXUS has said what it needs a permission for, and is in the words that ask for it."""
    room.loudspeaker.skip()
    async with asyncio.timeout(5):
        while not room.assistant.view.said.endswith("Shall I?"):
            await asyncio.sleep(0.005)


async def test_a_yes_over_its_question_is_an_answer(room: Room, shop: str) -> None:
    await awake(room)
    room.loudspeaker.takes = 30
    room.engine.next.append("start the backend of shop")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await the_question(room)
    room.loudspeaker.takes = 0.0
    await over_it(room, "Yes.")
    await room.until(Mode.LISTENING)
    assert room.assistant.view.asking is None


async def test_a_yes_before_it_has_said_what_for_allows_nothing(room: Room, shop: str) -> None:
    """Somebody says yes to somebody else while NEXUS begins to ask. The question is asked to its end."""
    await awake(room)
    room.loudspeaker.takes, room.engine.seconds = 30, 6.0
    room.engine.next.append("start the backend of shop")
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.settle()
    plan = room.nexus.runner.active[0]
    room.clock.now += 2.0
    await over_it(room, "Yes.")
    assert (room.mode, room.assistant.view.asking) == (Mode.SPEAKING, plan.id)
    assert not any(step.allowed for step in plan.steps)
    await the_question(room)
    room.clock.now += 5.0
    room.engine.next.append("Yes.")
    await room.hear(SPEECH, SPEECH, 0)
    await room.settle()
    assert room.assistant.view.asking == plan.id, "after it stopped for nothing once, a yes needs its name"
    await over_it(room, "Jarvis, yes.")
    assert room.assistant.view.asking is None


async def test_who_speaks_while_the_next_sentence_is_being_made_stops_it_too(room: Room) -> None:
    """A slow computer, or a model that still writes: nothing is played, and NEXUS is not done."""
    await speaking(room)
    room.assistant._echo.still = True  # type: ignore[attr-defined]
    await room.hear(0, 0, 0, 0)
    assert room.mode is Mode.SPEAKING
    await over_it(room, "Stop.")
    assert room.mode is Mode.LISTENING and not room.loudspeaker.playing


async def test_when_its_voice_fails_while_somebody_speaks_it_listens(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There is nothing to go back to. It must not wait for a sentence that never comes."""
    fails = asyncio.Event()

    async def sound(text: str, language: str) -> tuple[np.ndarray, int]:
        if room.engine.spoken:
            await fails.wait()
            raise VoiceError("The voice stopped.")
        room.engine.spoken.append(text)
        return np.zeros(RATE // 10, np.float32), RATE

    await awake(room)
    monkeypatch.setattr(room.engine, "sound", sound)
    room.engine.spoken.clear()
    answer = "Your disk is nearly full today. The largest folder is the one with films."
    room.assistant._begin(room.assistant._speak(answer, Language.ENGLISH))
    await room.until(Mode.SPEAKING)
    await room.quiet(0.3)
    await room.hear(SPEECH)
    assert room.mode is Mode.HEARING
    fails.set()
    await room.settle()
    room.engine.next.append("how much RAM is free?")
    monkeypatch.undo()
    await room.hear(SPEECH, SPEECH, 0)
    await room.settle()
    assert room.assistant._stopped_at is None
    assert asked(room)[-1] == "how much RAM is free?"


async def test_what_begins_with_its_last_word_is_heard_whole(room: Room) -> None:
    """The room still holds the voice of NEXUS, and somebody has begun to answer. That moment is not lost."""
    await speaking(room, takes=0.3)
    heard = room.engine.next
    await room.hear(0, 0)
    while room.mode is not Mode.LISTENING:
        await asyncio.sleep(0.01)
    heard.append("how much RAM is free?")
    room.loudspeaker.takes = 0.0
    await room.hear(SPEECH, SPEECH, 0)
    await room.settle()
    assert asked(room)[-1] == "how much RAM is free?"


async def test_stopped_by_hand_or_turned_off_while_it_makes_up_its_mind(room: Room) -> None:
    await speaking(room)
    room.engine.may_end.clear()
    await over_it(room, "and now the weather")
    assert room.mode is Mode.HEARING
    room.assistant.hush()
    assert room.mode is Mode.LISTENING
    room.engine.may_end.set()
    await room.settle()
    assert room.mode is Mode.LISTENING and not room.loudspeaker.playing, "the sentence does not come back"
    room.loudspeaker.takes = 0.0
    room.clock.now += 3
    await speaking(room)
    await room.hear(SPEECH)
    await room.set(microphone=False)
    assert room.mode is Mode.OFF and not room.loudspeaker.playing


async def test_without_the_hearing_only_its_name_stops_it(room: Room) -> None:
    await speaking(room)
    room.engine.ears = False
    await room.hear(SPEECH, SPEECH)
    assert room.mode is Mode.SPEAKING


@pytest.mark.parametrize(("stopped", "wanted"), [(0.05, 0.0), (1.5, 1.0), (2.9, 2.3), (4.5, 3.9)])
def test_it_goes_on_from_the_last_pause_or_a_little_back(stopped: float, wanted: float) -> None:
    sound = np.sin(np.arange(5 * RATE) / 5).astype(np.float32)
    sound[int(0.9 * RATE) : RATE] = 0
    assert back_to(sound, RATE, stopped) / RATE == pytest.approx(wanted, abs=0.03)


async def test_two_claps(room: Room) -> None:
    await room.set(microphone=True, wake_word=False, claps=True)
    await room.hear(CALL)
    assert room.mode is Mode.SLEEPING, "the phrase is off"
    await room.hear(CLAPS)
    assert (room.mode, room.assistant.view.by) == (Mode.LISTENING, "claps")
    await room.set(claps=False)
    await room.assistant.sleep()
    assert (room.mode, room.microphone.hear) == (Mode.OFF, None), "nothing to wait for, so nothing listens"


async def test_a_spoken_yes_allows_what_is_easy_to_undo(room: Room, shop: str) -> None:
    await awake(room)
    room.engine.next.append("start the backend of shop")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    assert "permission" in room.assistant.view.said
    assert "backend" in room.assistant.view.said
    await room.ask("Yes, go ahead.")
    async with asyncio.timeout(20):
        while room.nexus.operator.busy:
            await asyncio.sleep(0.05)
    assert [run.view().state for run in room.nexus.supervisor.runs] == ["running"]


async def said_and_asked(room: Room, order: str) -> str:
    """Say an order and wait for the question NEXUS asks before it does it."""
    room.engine.next.append(order)
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    return room.assistant.view.said


async def test_what_is_asked_for_is_done_without_a_question_once_the_user_chose_so(room: Room, shop: str) -> None:
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    await room.ask("start the backend of shop")
    async with asyncio.timeout(20):
        while room.nexus.operator.busy:
            await asyncio.sleep(0.05)
    assert not room.assistant.view.asking
    assert [run.view().state for run in room.nexus.supervisor.runs] == ["running"]
    await room.nexus.operator.halt()


async def test_ending_a_program_is_asked_aloud_and_a_spoken_yes_is_enough(room: Room) -> None:
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    question = await said_and_asked(room, "force close frobnicator")
    assert "permission" in question, "it cannot be undone, so this one is still asked"
    assert "screen" not in question, "and no click is needed for it"
    await room.ask("Yes.")
    assert not room.assistant.view.asking
    assert "not running" in " ".join(room.engine.spoken[-2:]), "it went to do it, and found no such program"


async def test_an_order_that_nobody_gave_nexus_is_not_carried_out_and_not_asked_about(room: Room) -> None:
    """While it listens, NEXUS hears the room. An order from the other end of it is somebody talking to somebody."""
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    await room.ask("Keep listening.")
    room.clock.now += 20
    spoken, windows = len(room.engine.spoken), summons(room)
    await room.ask("close frobnicator", FAR)
    assert (len(room.engine.spoken), summons(room)) == (spoken, windows)
    assert not room.nexus.runner.active and room.nexus.plans.recent() == []


async def test_a_spoken_no_leaves_everything_as_it_is(room: Room, shop: str) -> None:
    await awake(room)
    room.engine.next.append("start the backend of shop")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    await room.until(Mode.LISTENING)
    await room.ask("No.")
    assert not room.nexus.supervisor.runs
    assert not room.nexus.runner.active


async def test_a_missing_microphone_is_said_and_tried_again(room: Room) -> None:
    room.microphone.missing = True
    await room.set(microphone=True, wake_word=True)
    assert room.mode is Mode.ERROR
    assert room.assistant.view.problem == "No microphone is connected."
    room.microphone.missing = False
    room.clock.now += 6
    await room.until(Mode.SLEEPING)
    assert room.microphone.lost
    room.microphone.lost()
    await room.until(Mode.ERROR)


async def test_without_the_hearing_model_it_says_what_is_missing(room: Room) -> None:
    room.engine.ears = False
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL)
    await room.until(Mode.SLEEPING)
    assert "Download Hearing" in room.engine.spoken[-1]


async def test_the_large_models_leave_the_memory_after_a_while(room: Room) -> None:
    await awake(room)
    await room.assistant.sleep()
    await room.quiet(1)
    assert room.engine.released == 0
    room.clock.now += 200
    await room.quiet(0.2)
    assert room.engine.released == 1
    room.clock.now += 900
    await room.quiet(0.2)
    assert room.engine.released == 1, "once is enough"


async def test_where_there_is_a_lot_of_memory_they_stay_for_the_next_call(room: Room) -> None:
    """To read them again takes longer than an answer, and most calls come more than three minutes after the last one."""
    room.plenty = True
    await awake(room)
    await room.assistant.sleep()
    room.clock.now += 900
    await room.quiet(0.2)
    assert room.engine.released == 0
    # Another program needs it now. That is noticed within half a minute.
    room.plenty = False
    await room.quiet(0.2)
    assert room.engine.released == 0
    room.clock.now += 31
    await room.quiet(0.2)
    assert room.engine.released == 1


async def test_they_do_not_stay_for_ever(room: Room) -> None:
    room.plenty = True
    await awake(room)
    await room.assistant.sleep()
    room.clock.now += 1801
    await room.quiet(0.2)
    assert room.engine.released == 1


async def test_while_somebody_waits_it_asks_for_the_fast_cores(room: Room) -> None:
    """Windows keeps a program without a window on the slow ones, and a sentence took three times as long to say."""
    await awake(room)
    assert room.paces == [True]
    await room.assistant.sleep()
    await room.quiet(0.2)
    assert room.paces == [True], "the answer may still be on its way"
    room.clock.now += 21
    await room.quiet(0.2)
    assert room.paces == [True, False]


async def test_a_first_sentence_that_is_there_as_sound_is_heard_at_once(room: Room) -> None:
    await awake(room)
    room.engine.prepared.append("Done.")
    room.engine.spoken.clear()
    await room.assistant._speak("Done. YouTube is open in your browser.", Language.ENGLISH)
    assert room.engine.spoken == ["Done.", "YouTube is open in your browser."]
    room.engine.prepared.clear()
    room.engine.spoken.clear()
    await room.assistant._speak("Done. YouTube is open.", Language.ENGLISH)
    assert room.engine.spoken == ["Done. YouTube is open."], "nothing is won by two sounds that have to be made"


@pytest.mark.parametrize(("pace", "first"), [(None, "Good evening, sir. It is dry."), (0.7, "Good evening, sir.")])
async def test_a_slow_voice_begins_with_less(room: Room, pace: float | None, first: str) -> None:
    await awake(room)
    room.engine.pace = pace
    room.engine.spoken.clear()
    await room.assistant._speak("Good evening, sir. It is dry. The rain comes back on Thursday.", Language.ENGLISH)
    assert room.engine.spoken[0] == first


async def test_the_files_are_read_through_once_when_the_computer_has_started(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("nexus.voice.assistant._SETTLED", 0.0)
    await room.assistant._settle()
    assert room.engine.fetched == 0, "there is no room to keep them near"
    room.plenty = True
    await room.assistant._settle()
    assert room.engine.fetched == 1


# -- what Walid found with 0.2.0: it listened on, and a second call was met with silence --------------------------


def first_greeting(spoken: list[str]) -> bool:
    """One sentence and no other: the greeting of the first call in hours, whatever the hour says it with."""
    return len(spoken) == 1 and spoken[0].endswith(". What do you need?")


def summons(room: Room) -> int:
    return len(room.shell.did("summon"))


async def test_a_call_in_a_conversation_that_is_already_open_is_answered_like_the_first(room: Room) -> None:
    """NEXUS listens on after the first call. Somebody who hid its window, or was away, calls it again."""
    await awake(room)
    await room.ask("Keep listening.")
    await room.ask("how much RAM is free?")
    room.clock.now += 60
    await room.quiet(1)
    assert room.mode is Mode.LISTENING
    shown, played, said = summons(room), len(room.loudspeaker.played), len(room.engine.spoken)
    await room.hear(CALL)
    assert summons(room) == shown + 1, "the window comes again"
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    assert len(room.engine.spoken) == said + 1, "and it says that it is there"
    assert len(room.loudspeaker.played) == played + 1
    assert asked(room) == ["how much RAM is free?"], "a call is not an order"


async def test_a_microphone_that_hears_its_user_softly_is_helped(room: Room) -> None:
    """The detector of speech misses short words of a soft voice: “stop”, “yes”. How soft it is, the call says."""
    await room.set(microphone=True, wake_word=True)
    for spoken, helped in ((9000, 1.0), (900, pytest.approx(3.8, abs=0.6)), (60, pytest.approx(7.9, abs=0.1))):
        room.assistant._recent.clear()
        name = np.sin(np.arange(BLOCK * 8) / 9) * spoken
        room.assistant._recent.extend(name.astype(np.int16).reshape(8, BLOCK))
        await room.assistant.wake("phrase", "hey_jarvis", greet=False)
        await room.hear(0)
        assert room.engine.louder[-1] == helped, spoken


async def test_two_claps_call_it_again_in_an_open_conversation_but_not_over_somebody_speaking(room: Room) -> None:
    await room.set(microphone=True, claps=True)
    await room.hear(CLAPS)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    room.clock.now += 3
    shown = summons(room)
    await room.hear(SPEECH, CLAPS)
    assert summons(room) == shown, "a clap in the middle of a sentence is a sound of the sentence"
    await room.hear(0)
    await room.until(Mode.LISTENING)
    room.clock.now += 3
    await room.hear(CLAPS)
    assert summons(room) == shown + 1


async def test_claps_are_heard_in_the_sound_before_the_computer_cleans_it(room: Room) -> None:
    """The noise cleaner of a laptop lets a voice through and takes two claps for noise."""
    room.microphone.plain = True
    await room.set(microphone=True, claps=True)
    assert room.microphone.uncleaned
    room.microphone.uncleaned(block(CLAPS))
    await room.hear(0)
    await room.quiet(1)
    assert summons(room) == 1
    # What was clapped more than a second ago, while NEXUS spoke, is gone. And its own ear is never asked.
    assert room.assistant._plain.maxlen == 12


async def test_a_line_that_gives_nothing_does_not_make_it_deaf_to_claps(room: Room) -> None:
    room.microphone.plain = True
    await room.set(microphone=True, claps=True)
    await room.hear(CLAPS)
    assert summons(room) == 0, "for a moment, what comes on the other line counts"
    await room.quiet(4.2)
    await room.hear(CLAPS)
    assert summons(room) == 1


async def test_the_second_line_is_there_only_for_claps(room: Room) -> None:
    room.microphone.plain = True
    await room.set(microphone=True, wake_word=True, claps=False)
    assert room.microphone.hear and room.microphone.uncleaned is None
    await room.set(claps=True)
    assert room.microphone.uncleaned
    await room.set(claps=False)
    assert room.microphone.hear and room.microphone.uncleaned is None
    await room.assistant.begin_trial()
    assert room.microphone.uncleaned, "a trial counts them whatever is chosen"
    await room.assistant.end_trial()
    assert room.microphone.uncleaned is None


async def test_what_was_nearly_two_claps_is_written_down_and_shown_in_a_trial(room: Room, tmp_path: Path) -> None:
    room.assistant._recorder = Recorder(tmp_path, clock=room.clock)
    await room.set(microphone=True, claps=True)
    nearly = Pair(sure=1.2, weaker=0.4, apart=3.0, before=-40.0, between=-40.0, after=-2.0, room=-31.0)
    room.claps.missed = nearly, nearly.against(0.4)
    await room.hear(0)
    room.claps.missed = None
    await room.hear(0)
    [line] = [line for line in recorded(tmp_path) if line["kind"] == "claps"]
    assert (line["against"], line["sure"], line["room"], line["plain"]) == ("after", 1.2, -31.0, False)

    trial = await room.assistant.begin_trial()
    room.claps.missed = nearly, "after"
    await room.hear(0)
    assert (trial.claps, trial.missed) == (0, "after")
    room.claps.missed = None
    await room.hear(CLAPS)
    assert (trial.claps, trial.missed) == (1, "")


@pytest.mark.parametrize("words", ["Jarvis?", "Hey Jarvis.", "Hey, wake up.", "Wake up!", "Are you there?"])
async def test_its_name_alone_or_wake_up_is_a_call_when_it_is_read_as_words(room: Room, words: str) -> None:
    """The detector missed it, or the user said “wake up” without the name. The hearing read it: NEXUS answers."""
    await awake(room)
    room.clock.now += 4
    shown, said = summons(room), len(room.engine.spoken)
    await room.ask(words)
    assert summons(room) > shown
    assert len(room.engine.spoken) == said + 1
    assert room.engine.spoken[-1] in {"Yes?", "I'm here.", "I'm listening."}
    assert not room.nexus.conversations.recent(), "nothing was asked of the computer"


async def test_the_window_comes_back_for_every_order_and_leaves_with_every_go_to_sleep(room: Room) -> None:
    await awake(room)
    shown = summons(room)
    await room.ask("how much RAM is free?")
    assert summons(room) > shown, "an order that was taken is shown, wherever the user is"
    await room.ask("Go to sleep.")
    assert room.shell.did("dismiss") == [(False, True)]
    shown = summons(room)
    room.clock.now += 60
    await room.hear(CALL)
    assert summons(room) == shown + 1, "called again, it comes again"
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    await room.ask("Go to sleep.")
    assert room.shell.did("dismiss") == [(False, True)] * 2, "the second time too"


async def test_the_whole_window_comes_with_the_call_for_whoever_chose_it(room: Room) -> None:
    """It takes the place of what is there. So an answer does not bring it back over what NEXUS has just opened, and it
    leaves when it is told to sleep, but not by itself: somebody may still be reading in it."""
    await room.set(shows="full")
    await awake(room)
    assert room.shell.did("summon") == [("full",)], "once, also with a greeting right after it"
    room.clock.now += 3
    await room.ask("how much RAM is free?")
    assert {view for (view,) in room.shell.did("summon")[1:]} == {"aside"}
    room.clock.now += 3
    await room.hear(CALL)
    assert room.shell.did("summon")[-1] == ("full",), "called again, it comes again"
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    room.clock.now += 60
    await room.quiet(1)
    await room.until(Mode.SLEEPING)
    assert room.shell.did("dismiss") == [(False, False)], "nobody sent it away: somebody may hold the small one"
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    await room.ask("Go to sleep.")
    assert room.shell.did("dismiss")[1:] == [(True, True)]


@pytest.mark.parametrize("said", ["Turn off.", "Jarvis, turn off please", "Éteins-toi.", "tfi", "Close the window."])
async def test_told_to_turn_off_it_rests_and_every_window_goes(room: Room, said: str) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    spoken = len(room.engine.spoken)
    await room.ask(said)
    assert room.mode is Mode.SLEEPING
    assert room.shell.did("dismiss") == [(True, True)]
    assert len(room.engine.spoken) == spoken, "it goes without a word"
    room.clock.now += 60
    await room.hear(CALL)
    assert room.assistant.view.mode is not Mode.SLEEPING, "and it still hears its name"


# -- what the user asked to be told ----------------------------------------------------------------------------


def due(room: Room, text: str, kind: str = "reminder") -> None:
    room.nexus.bus.publish("notification", room.nexus.notifications.add(kind, text))


async def told(room: Room, sentences: int) -> str:
    """Everything it has said, once it has said this much and rests again."""
    async with asyncio.timeout(5):
        while len(room.engine.spoken) < sentences or room.assistant._awake or room.assistant._to_tell:
            await asyncio.sleep(0.005)
    return " ".join(room.engine.spoken)


async def test_a_reminder_is_said_aloud_over_whatever_is_open_and_nexus_rests_again(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    due(room, "Drink water")
    assert await told(room, 1) == "Reminder: Drink water"
    assert room.mode is Mode.SLEEPING
    assert room.shell.did("summon") == [("overlay",)]
    assert room.shell.did("dismiss") == [], "the small window stays until it was read, and leaves by itself"
    assert room.assistant.view.said == "Reminder: Drink water"


async def test_a_reminder_does_not_open_a_microphone_that_is_off(room: Room) -> None:
    due(room, "Boire de l'eau")
    assert await told(room, 1) == "Rappel : Boire de l'eau"
    assert (room.mode, room.microphone.opened, room.assistant.view.microphone) == (Mode.OFF, 0, False)


async def test_the_voice_leaves_the_memory_again_after_a_reminder(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.clock.now += 900
    await room.quiet(0.2)
    rested = room.engine.released
    due(room, "Drink water")
    await told(room, 1)
    room.clock.now += 200
    await room.quiet(0.2)
    assert room.engine.released == rested + 1


async def test_a_reminder_waits_until_the_conversation_is_over(room: Room) -> None:
    await awake(room)
    before = list(room.engine.spoken)
    due(room, "Drink water")
    due(room, "Good morning. All your projects are committed.", "briefing")
    await room.settle()
    assert room.mode is Mode.LISTENING
    assert room.engine.spoken == before
    await room.assistant.sleep()
    said = await told(room, len(before) + 3)
    assert said.endswith("Reminder: Drink water Good morning. All your projects are committed.")
    assert room.mode is Mode.SLEEPING


async def test_what_nexus_finds_out_by_itself_is_not_said(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    due(room, "The memory is nearly full", "alert")
    await room.settle()
    assert (room.mode, room.engine.spoken, room.shell.did("summon")) == (Mode.SLEEPING, [], [])


async def test_an_order_with_a_schedule_is_offered_aloud_and_a_spoken_yes_turns_it_on(room: Room) -> None:
    await awake(room)
    await room.ask("every day at 9 open Spotify")
    assert room.engine.spoken[-2:] == ["Every day at 09:00: open Spotify.", "Shall I turn it on?"]
    assert room.nexus.automations.all() == []
    await room.ask("yes")
    (kept,) = room.nexus.automations.all()
    assert kept["enabled"]


# -- a call that is not clear -------------------------------------------------------------------------------------


@pytest.mark.parametrize("read", ["Hey Jarvis.", "Hey, Jervis!", "Wake up, Jarvis.", "Okay. Hi Jarvis."])
async def test_what_may_be_a_call_wakes_it_once_the_hearing_has_read_the_name(room: Room, read: str) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append(read)
    await room.hear(0, 0, PERHAPS)
    await room.settle()
    assert room.assistant.view.by == "phrase" and room.mode is not Mode.SLEEPING
    assert summons(room) == 1


@pytest.mark.parametrize("read", ["Hey Travis.", "Do you know Jarvis?", "The service is down.", ""])
async def test_what_only_sounded_like_a_call_wakes_nobody_and_is_told_to_nobody(room: Room, read: str) -> None:
    await room.set(microphone=True, wake_word=True)
    told: list[Any] = []
    room.assistant._recorder.note = lambda kind, **values: told.append((kind, values))  # type: ignore[method-assign]
    room.engine.next.append(read)
    await room.hear(0, 0, PERHAPS, 0, 0)
    await room.settle()
    assert (room.mode, summons(room), room.assistant.view.heard) == (Mode.SLEEPING, 0, "")
    assert ("second look", {"phrase": "hey_jarvis", "score": 0.4, "taken": False}) in told
    assert not read or read not in repr(told)


async def test_an_order_in_the_same_breath_is_not_lost_while_the_call_is_read(room: Room) -> None:
    """On a slow computer the hearing is read from the disk first, and the user speaks on."""
    await room.set(microphone=True, wake_word=True)
    room.engine.may_end.clear()
    room.engine.next += ["Hey Jarvis", "how much RAM is free?"]
    await room.hear(0, PERHAPS, SPEECH, SPEECH, SPEECH, 0, 0)
    assert room.mode is Mode.SLEEPING, "still being read"
    room.engine.may_end.set()
    async with asyncio.timeout(5):
        while room.mode is Mode.SLEEPING:
            await asyncio.sleep(0.005)
    await room.quiet(1)
    async with asyncio.timeout(10):
        while not any(
            m["role"] == "nexus" for m in room.nexus.conversations.messages(room.assistant.view.conversation or "")
        ):
            await asyncio.sleep(0.01)
    asked = [
        m["text"]
        for m in room.nexus.conversations.messages(room.assistant.view.conversation or "")
        if m["role"] == "user"
    ]
    assert asked == ["how much RAM is free?"]


async def test_a_short_order_that_was_over_before_the_call_had_been_read_is_carried_out(room: Room) -> None:
    """“Hey Jarvis, open Chrome.” takes less time than finding out that this was a call. It is no reason to greet."""
    await room.set(microphone=True, wake_word=True)
    room.engine.patience = 6  # a real detector takes half a second to say that a sentence is over
    room.engine.may_end.clear()
    room.engine.next += ["Hey Jarvis, open", "Jarvis, open Chrome."]
    await room.hear(0, 0, PERHAPS, *[SPEECH] * 9, 0)
    assert room.mode is Mode.SLEEPING, "still being read"
    room.engine.may_end.set()
    async with asyncio.timeout(5):
        while room.mode is Mode.SLEEPING:
            await asyncio.sleep(0.005)
    room.engine.may_end.clear()
    await room.quiet(1)  # the order takes its time to be read as well, longer than NEXUS waits before it greets
    room.engine.may_end.set()
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]
    assert not any("need" in text for text in room.engine.spoken), room.engine.spoken


async def test_who_waited_for_the_call_to_be_read_is_greeted_without_waiting_again(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.may_end.clear()
    room.engine.next.append("Hey Jarvis.")
    await room.hear(0, 0, PERHAPS, *[0] * 10)
    room.engine.may_end.set()
    async with asyncio.timeout(5):
        while room.mode is Mode.SLEEPING:
            await asyncio.sleep(0.005)
    await room.hear(0)
    await room.answered()
    assert first_greeting(room.engine.spoken), room.engine.spoken


async def test_a_television_does_not_keep_the_hearing_busy_all_day(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    for _ in range(12):
        room.engine.next.append("The service is down.")
        await room.hear(PERHAPS, 0)
        await room.settle()
        room.clock.now += 5
    assert len(room.engine.next) == 6, "six looks in ten minutes, and no more"
    room.clock.now += 700
    await room.hear(PERHAPS, 0)
    await room.settle()
    assert len(room.engine.next) == 5


async def test_without_the_hearing_only_a_clear_call_counts(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.ears = False
    room.engine.next.append("Hey Jarvis")
    await room.hear(PERHAPS, 0)
    await room.settle()
    assert room.mode is Mode.SLEEPING and room.engine.next == ["Hey Jarvis"]


# -- the voice of its owner ---------------------------------------------------------------------------------------


async def test_it_learns_a_voice_from_three_sentences_and_none_of_them_wakes_it(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.assistant.learn()
    await room.settle()
    steps = []
    for said in ("Hey Jarvis, one.", "Wake up Jarvis, two.", "Hey Jarvis, three."):
        lesson = room.assistant.view.lesson
        assert lesson is not None and lesson.state == "listening"
        steps.append((lesson.step, lesson.of, lesson.sentence))
        room.engine.next.append(said)
        await room.hear(CALL, SPEECH, SPEECH, 0)
        await room.settle()
        assert room.mode is Mode.SLEEPING and summons(room) == 0
    assert steps == [(1, 3, "Hey Jarvis, one."), (2, 3, "Wake up Jarvis, two."), (3, 3, "Hey Jarvis, three.")]
    assert (room.assistant.view.lesson, room.assistant.view.knows_you) == (None, True)
    room.clock.now += 5
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING, "and then it is called as ever"
    await room.assistant.sleep()
    await room.assistant.unlearn()
    assert not room.assistant.view.knows_you and not room.engine.owner.known


async def test_a_sentence_that_was_not_the_one_is_asked_for_again(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.assistant.learn()
    await room.settle()
    room.engine.next.append("and now the weather")
    await room.hear(SPEECH, SPEECH, 0)
    await room.settle()
    lesson = room.assistant.view.lesson
    assert lesson is not None and (lesson.step, lesson.problem) == (1, "Once more, please.")


async def test_a_lesson_that_nobody_reads_ends_by_itself_and_teaches_nothing(room: Room, monkeypatch: Any) -> None:
    monkeypatch.setattr("nexus.voice.assistant._SAY_WITHIN", 0.05)
    await room.set(microphone=True, wake_word=True)
    await room.assistant.learn()
    async with asyncio.timeout(5):
        while room.assistant.view.lesson:
            await asyncio.sleep(0.01)
    view = room.assistant.view
    assert (view.knows_you, view.mode, view.microphone) == (False, Mode.SLEEPING, True)
    assert view.problem.startswith("Nothing was said")


@pytest.mark.parametrize("ends", ["the microphone is turned off", "it is stopped by hand", "it is called by hand"])
async def test_a_lesson_can_be_left_at_any_moment(room: Room, ends: str) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.assistant.learn()
    await room.settle()
    if ends == "the microphone is turned off":
        await room.set(microphone=False)
        assert room.microphone.hear is None
    elif ends == "it is stopped by hand":
        await room.assistant.unlearn()
        assert room.mode is Mode.SLEEPING
    else:
        await room.assistant.wake("shortcut")
        assert room.mode is Mode.LISTENING
    await room.settle()
    assert (room.assistant.view.lesson, room.assistant.view.knows_you) == (None, False)


async def test_a_lesson_needs_the_microphone_and_the_hearing(room: Room) -> None:
    with pytest.raises(VoiceError, match="microphone is off"):
        await room.assistant.learn()
    await room.set(microphone=True)
    room.engine.ears = False
    with pytest.raises(VoiceError, match="Hearing is not installed"):
        await room.assistant.learn()
    assert room.assistant.view.lesson is None


async def test_a_network_that_cannot_be_fetched_is_said_and_changes_nothing(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.owner.problem = "The download stopped. Check the connection and try again."
    await room.assistant.learn()
    await room.settle()
    view = room.assistant.view
    assert (view.lesson, view.knows_you, view.problem) == (None, False, room.engine.owner.problem)


@pytest.mark.parametrize(("read", "wakes"), [("Hey Jarvis.", True), ("Hey, charge us.", False)])
async def test_a_call_in_another_voice_is_read_before_it_counts(room: Room, read: str, wakes: bool) -> None:
    """A guest still calls it, a moment later. A television that says something like its name does not."""
    room.engine.owner.known, room.engine.owner.like = True, 0.05
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append(read)
    await room.hear(0, 0, CALL, 0, 0, 0)
    await room.settle()
    assert room.engine.next == []
    assert (room.mode is not Mode.SLEEPING) is wakes


async def test_what_its_owner_may_have_called_is_read_however_often_there_was_something(room: Room) -> None:
    room.engine.owner.known, room.engine.owner.like = True, 0.05
    await room.set(microphone=True, wake_word=True)
    for _ in range(8):
        room.engine.next.append("The service is down.")
        await room.hear(PERHAPS, 0)
        await room.settle()
        room.clock.now += 5
    assert len(room.engine.next) == 2, "a television is read six times in ten minutes"
    room.engine.next[:], room.engine.owner.like = ["Hey Jarvis."], 0.9
    await room.hear(PERHAPS, 0)
    await room.settle()
    assert room.mode is not Mode.SLEEPING


@pytest.mark.parametrize(
    ("score", "like", "becomes"),
    [
        (0.97, None, "a call"),
        (0.85, None, "read"),
        (0.15, None, "nothing"),
        (0.85, 0.6, "a call"),  # its owner
        (0.15, 0.6, "read"),
        (0.97, 0.1, "read"),  # a guest, or a television
        (0.97, 0.3, "a call"),  # it cannot be told
        (0.15, 0.1, "nothing"),
    ],
)
def test_what_a_voice_adds_to_something_like_a_call(score: float, like: float | None, becomes: str) -> None:
    found = weighed(Heard("hey_jarvis", score, sure=score >= 0.95), like)
    assert ("nothing" if found is None else "a call" if found.sure else "read") == becomes


@pytest.mark.parametrize(
    ("before", "speech", "alone"),
    [(0, 1.0, True), (200, 1.0, True), (450, 1.0, False), (900, 1.0, False), (900, 0.0, True), (900, 0.4, True)],
)
def test_who_calls_begins_to_speak(before: int, speech: float, alone: bool) -> None:
    call = [block(kind) for kind in (*[0] * 6, *[900] * 10, 0, 0)]
    assert stands_alone([*[block(before)] * 14, *call], lambda sound, seconds: speech) is alone
    assert stands_alone(call, lambda sound, seconds: speech), "nothing was heard before it"


def test_a_clear_call_in_the_middle_of_a_sentence_is_read_when_its_name_is_over() -> None:
    found = weighed(Heard("hey_jarvis", 0.97), None, alone=False)
    assert found == Heard("hey_jarvis", 0.97, sure=False, known=True, early=True)
    assert weighed(Heard("hey_jarvis", 0.97), 0.6, alone=False) == found, "whoever said it"


@pytest.mark.parametrize(
    ("read", "wakes"), [("he said stop it. Hey Jarvis.", True), ("Je vous en supplie, arrêtez.", False)]
)
async def test_what_sounds_like_a_call_in_the_middle_of_a_sentence_is_read_first(
    room: Room, read: str, wakes: bool
) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append(read)
    await room.hear(*[TALK] * 26, CALL)
    assert room.mode is Mode.SLEEPING and room.engine.next == [read], "the name may not be over yet"
    await room.hear(0, 0, 0)
    await room.settle()
    assert room.engine.next == [] and room.engine.named[0] == "Jarvis", "and it is told what the detector heard"
    assert (room.mode is not Mode.SLEEPING) is wakes


async def test_a_call_beside_a_machine_that_is_as_loud_is_answered_at_once(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    room.engine.speech = 0.1
    await room.hear(*[TALK] * 26, CALL)
    assert room.mode is Mode.LISTENING


async def test_a_call_after_a_quiet_moment_is_answered_at_once_although_somebody_was_speaking(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.hear(*[TALK] * 20, *[0] * 26, CALL)
    assert room.mode is Mode.LISTENING


def test_what_is_hardly_like_a_call_is_read_six_times_in_ten_minutes_at_most() -> None:
    read_at = deque([0.0, 1.0, 2.0, 3.0, 4.0, 5.0], maxlen=6)
    faint, likely = Heard("hey_jarvis", 0.3, sure=False), Heard("hey_jarvis", 0.6, sure=False)
    assert not worth_reading(faint, 60.0, read_at)
    assert worth_reading(faint, 700.0, read_at) and worth_reading(faint, 60.0, deque([0.0], maxlen=6))
    assert worth_reading(likely, 60.0, read_at), "what is more likely a call than not is always read"
    assert worth_reading(replace(faint, known=True), 60.0, read_at), "and so is the voice of its owner"


def test_the_better_the_hearing_knows_the_name_the_more_waits_for_it() -> None:
    known, phrases = heads(), ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
    european, darija, none = (levels(known, phrases, hears) for hears in ("european", "darija", ""))
    assert set(european) == set(darija) == set(none) == set(phrases)
    assert all(none[name] < darija[name] <= european[name] for name in phrases)


async def test_a_voice_that_is_known_allows_nothing(room: Room, shop: str) -> None:
    """What needs a yes needs it from everybody: a voice can be imitated, and recorded, and played again."""
    room.engine.owner.known, room.engine.owner.like = True, 1.0
    await awake(room)
    room.engine.next.append("start the backend of shop")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    async with asyncio.timeout(5):
        while not room.assistant.view.asking:
            await asyncio.sleep(0.01)
    (plan,) = room.nexus.runner.active
    assert not any(step.allowed for step in plan.steps)
    assert not room.nexus.supervisor.runs
    await room.nexus.runner.stop_everything()


# -- a call is answered at once ----------------------------------------------------------------------------------


async def test_a_call_is_answered_without_reading_anything(room: Room) -> None:
    """The name is over when NEXUS wakes. Answering it needs neither the large hearing model nor its patience."""
    room.engine.patience, room.engine.reading = 8, 30.0
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL)
    await room.quiet(0.7)
    async with asyncio.timeout(2):
        while not room.engine.spoken:
            await asyncio.sleep(0.005)
    await room.until(Mode.LISTENING)
    assert first_greeting(room.engine.spoken)


async def test_a_word_in_one_breath_with_the_name_is_obeyed_though_the_call_was_answered(room: Room) -> None:
    """“Jarvis, louder”: a word this short is over before NEXUS answers the call. It is read meanwhile, and obeyed."""
    room.engine.patience = 8
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("Hey Jarvis, speak louder.")
    before = room.nexus.settings.current.voice.volume
    await room.hear(CALL, SPEECH, SPEECH, SPEECH)
    await room.quiet(1)
    async with asyncio.timeout(3):
        while room.nexus.settings.current.voice.volume == before:
            await asyncio.sleep(0.005)
    await room.until(Mode.LISTENING)
    assert room.engine.spoken[-1] == "I'll speak louder."


async def test_the_end_of_the_name_read_while_the_call_is_answered_changes_nothing(room: Room) -> None:
    room.engine.patience = 8
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("Hey Jarvis.")
    await room.hear(CALL, SPEECH, SPEECH, SPEECH)
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    await room.settle()
    assert first_greeting(room.engine.spoken)
    assert not room.engine.next, "it was read"
    assert not room.nexus.conversations.recent()


async def test_a_name_that_ends_a_moment_late_is_still_answered_without_reading_it(room: Room) -> None:
    """The detector knows the name before its last syllable is over. That is no order in the same breath."""
    room.engine.patience, room.engine.reading = 8, 30.0
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL, SPEECH, SPEECH, SPEECH, SPEECH)
    await room.quiet(0.5)
    async with asyncio.timeout(2):
        while not room.engine.spoken:
            await asyncio.sleep(0.005)
    assert first_greeting(room.engine.spoken), "though the hearing has not read a word yet"


async def test_a_room_that_rings_after_the_name_does_not_keep_its_answer_waiting(room: Room) -> None:
    """The detector of speech takes what a room answers for speech, for up to half a second after the last word."""
    room.engine.patience, room.engine.reading = 8, 30.0
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL, SPEECH, SPEECH, *[RINGS] * 9)
    async with asyncio.timeout(2):
        while not room.engine.spoken:
            await asyncio.sleep(0.005)
    assert first_greeting(room.engine.spoken), "and nothing had to be read for it"


async def test_an_order_in_one_breath_with_the_name_is_not_met_with_a_greeting(room: Room) -> None:
    room.engine.patience = 8
    await room.set(microphone=True, wake_word=True)
    room.engine.next.append("Hey Jarvis, how much RAM is free?")
    await room.hear(CALL, *[SPEECH] * 12)
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    assert asked(room) == ["how much RAM is free"]
    assert "need" not in " ".join(room.engine.spoken)


async def test_a_sound_too_short_to_be_a_word_after_the_name_does_not_leave_the_call_unanswered(room: Room) -> None:
    room.engine.patience = 8
    await room.set(microphone=True, wake_word=True)
    await room.hear(CALL, 0, 0, 0, 0, 0, SPEECH, SPEECH)  # still speaking when the patience ends
    session = room.assistant._session
    assert session is not None
    session.said = []  # the detector of speech drops what was too short
    await room.quiet(1)
    async with asyncio.timeout(2):
        while not room.engine.spoken:
            await asyncio.sleep(0.005)
    assert first_greeting(room.engine.spoken)


async def test_the_answers_to_a_call_are_made_before_anybody_calls(room: Room) -> None:
    room.nexus.settings.update({"interface": {"name": "Walid"}})
    await room.set(microphone=True, wake_word=True)
    await room.settle()
    assert room.engine.prepared[:3] == ["Yes, Walid?", "I'm here, Walid.", "I'm listening, Walid."]
    assert len(room.engine.prepared) == 5
    assert "What do you need?" in room.engine.prepared[3]
    assert room.engine.prepared[4] == "Done.", "after an order that is heard first"
    assert not room.engine.spoken, "made, not said"
    # Another name is another set of sentences. The same settings are not made twice.
    await room.set(volume=0.5)
    assert len(room.engine.prepared) == 5
    room.nexus.settings.update({"interface": {"name": "Sara"}})
    await room.set(volume=0.6)
    assert room.engine.prepared[5] == "Yes, Sara?"


async def test_nothing_is_made_ahead_for_a_nexus_that_does_not_greet_or_does_not_speak(room: Room) -> None:
    await room.set(microphone=True, wake_word=True, greeting=False)
    await room.set(greeting=True, speak=False)
    room.engine.voice = False
    await room.set(speak=True)
    assert not room.engine.prepared


# -- the words do not run ahead of the voice ---------------------------------------------------------------------

LONG = "Memory is at 20%, 6.2 GB are free. python uses the most, 1.3 GB."


async def test_the_words_are_shown_when_they_are_heard(room: Room) -> None:
    """The writing came up, and only then the voice: the window showed the answer while the voice was still being made."""
    await awake(room)
    room.engine.making, room.loudspeaker.takes = 0.15, 0.15
    seen: list[tuple[Mode, str]] = []

    async def watch() -> None:
        async with room.nexus.bus.subscribe() as events:
            while True:
                event = await events.get()
                if event.type == "voice.changed":
                    seen.append((Mode(event.data["mode"]), event.data["said"]))

    watching = asyncio.create_task(watch())
    await room.settle()
    turn = asyncio.create_task(room.assistant._speak(LONG, room.assistant._language, keep=True))
    await asyncio.sleep(0.05)
    assert (room.mode, room.assistant.view.said) == (Mode.THINKING, ""), "nothing is shown while nothing is heard"
    assert first_greeting(room.engine.spoken), "nothing new has been made yet"
    await turn
    watching.cancel()
    said = [text for mode, text in seen if mode is Mode.SPEAKING]
    parts = ["Memory is at 20%,", "6.2 GB are free.", "python uses the most, 1.3 GB."]
    assert said == [parts[0], " ".join(parts[:2]), LONG], "piece by piece, as each one begins to sound"
    assert room.engine.spoken[1:] == parts


async def test_a_voice_that_fails_does_not_take_the_answer_with_it(room: Room) -> None:
    await awake(room)
    made = room.engine.sound

    async def breaks(text: str, language: str) -> Any:
        if "python" in text:
            raise SoundError("The loudspeaker is gone.")
        return await made(text, language)

    room.engine.sound = breaks  # type: ignore[method-assign]
    await room.assistant._speak(LONG, room.assistant._language)
    assert room.assistant.view.said == LONG, "what could not be said is still shown"


async def test_without_a_voice_the_answer_is_shown_at_once(room: Room) -> None:
    await awake(room)
    await room.set(speak=False)
    turn = asyncio.create_task(room.assistant._speak(LONG, room.assistant._language))
    await asyncio.sleep(0.02)
    assert (room.mode, room.assistant.view.said) == (Mode.SPEAKING, LONG)
    turn.cancel()


async def test_a_second_call_while_the_answer_is_on_its_way_does_not_start_it_over(room: Room) -> None:
    """A user who is not answered at once calls again. That used to throw away what NEXUS was about to say."""
    await awake(room)
    room.engine.may_end.clear()
    room.engine.next.append("how much RAM is free?")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    assert room.mode is Mode.HEARING
    await room.hear(CALL)
    assert room.mode is Mode.HEARING, "it is still reading the first sentence"
    room.engine.may_end.set()
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    assert asked(room) == ["how much RAM is free?"]
    assert room.assistant.view.said.startswith("Memory is ")


async def test_a_trial_counts_and_does_not_wake(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.assistant.begin_trial()
    await room.hear(CALL, 0, CALL, CLAPS, 0)
    # What the detector is not sure of counts as it would without a trial: when the hearing has read the name.
    for words in ("Hey Jarvis.", "The service is down."):
        room.engine.next.append(words)
        await room.hear(PERHAPS, 0)
        await room.settle()
    assert room.mode is Mode.SLEEPING
    found = await room.assistant.end_trial()
    assert found is not None
    assert (found.phrases, found.claps) == ({"hey_jarvis": 3}, 1)
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING


def test_an_answer_is_spoken_in_short_pieces() -> None:
    text = "Done. PostgreSQL answers on port 5432. The backend of Sentinel AI answers on port 8000, as it should. Bye."
    cut = pieces(text)
    assert " ".join(piece for piece, _ in cut) == text
    assert len(cut) == 3
    assert [text[:end].endswith(piece) for piece, end in cut] == [True, True, True], "each ends where it says"
    assert cut[-1][1] == len(text)


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("Yes?", "Yes?"),
        ("Hello, Walid. What do you need?", "Hello, Walid. What do you need?"),
        ("Done. Downloads is open.", "Done. Downloads is open."),
        # Every figure is a word, so this is longer than it looks.
        ("Memory is at 20%, 6.2 GB are free. python uses the most, 1.3 GB.", "Memory is at 20%,"),
        (
            "The processor is at 12 percent, the memory at 61 percent and the disk at 70 percent. Nothing is wrong.",
            "The processor is at 12 percent,",
        ),
        (
            "The newest file in your downloads is called invoice.",
            "The newest file in your downloads is called invoice.",
        ),
        ("Le projet est ouvert, et le serveur tourne sur le port 3000.", "Le projet est ouvert,"),
        # No comma, so it breathes where a speaker does, and does not sound as if that were the end.
        ("Your project is open in VS Code and the server is running on port 3000.", "Your project is open in VS Code,"),
        (
            "Le projet est ouvert dans VS Code et le serveur tourne sur le port 3000.",
            "Le projet est ouvert dans VS Code,",
        ),
        # Too little before or after a breath is no clause.
        ("Chrome and Edge are open on the screen on your left hand side.", None),
        ("The newest file in your downloads folder is called Black and White.", None),
    ],
)
def test_the_first_piece_is_the_one_the_user_waits_for(text: str, first: str | None) -> None:
    """A short answer is one piece. A longer one begins with one sentence, and a long sentence with one clause."""
    cut = pieces(text)
    assert cut[0][0] == (first or text)
    # Whatever is said, what is shown is the text as it was written, up to there.
    assert text[: cut[0][1]] == (first or text).rstrip("," if first and first not in text else "")
    assert cut[-1][1] == len(text)


def test_the_pieces_grow_so_that_the_next_is_ready_in_time() -> None:
    """While the first is heard the second is made, so nobody waits in the middle of an answer."""
    text = (
        "Chrome uses the most memory, 3.2 GB of the 16 GB you have, and VS Code comes second with 1.1 GB. The rest is "
        "Windows itself, the antivirus and what starts with the computer, and none of it is out of the ordinary. You "
        "could close the tabs you do not need. Nothing else is wrong."
    )
    cut = pieces(text)
    assert [piece for piece, _ in cut] == [
        "Chrome uses the most memory,",
        "3.2 GB of the 16 GB you have,",
        "and VS Code comes second with 1.1 GB.",
        "The rest is Windows itself, the antivirus and what starts with the computer, and none of it is out of the "
        "ordinary.",
        "You could close the tabs you do not need. Nothing else is wrong.",
    ]
    assert [text[:end].endswith(piece) for piece, end in cut] == [True] * 5


def test_only_the_beginning_of_an_answer_is_cut_that_short() -> None:
    sentence = "Your project is open in VS Code and the server is running on port 3000."
    assert len(pieces(sentence)) == 2
    assert [piece for piece, _ in pieces(sentence, 100)] == [sentence]


def test_nothing_to_say_is_no_piece() -> None:
    assert pieces("") == pieces(" ... \n") == []


def test_the_levels_follow_the_sound() -> None:
    time = np.arange(RATE) / RATE
    low, high = (envelope(0.4 * np.sin(2 * np.pi * hertz * time), RATE) for hertz in (200, 3000))
    assert len(low) == 25
    assert np.argmax(low[5]) < np.argmax(high[5])
    assert max(max(row) for row in envelope(np.zeros(RATE, np.float32), RATE)) == 0


# -- the flight recorder ------------------------------------------------------------------------------------------


def recorded(folder: Path) -> list[dict[str, Any]]:
    return read(folder / "voice.jsonl")


async def test_a_call_and_an_order_leave_their_lines_and_no_words(room: Room, tmp_path: Path) -> None:
    room.assistant._recorder = Recorder(tmp_path, clock=room.clock)
    await awake(room)
    await room.ask("how much RAM is free?")
    lines = recorded(tmp_path)
    kinds = [line["kind"] for line in lines if line["kind"] != "mode"]
    assert kinds[:4] == ["microphone", "call", "summon", "audio"], "called, shown once, and answered aloud"
    turn = kinds[kinds.index("heard") :]
    assert turn[:4] == ["heard", "decision", "summon", "reply"]
    assert set(turn[4:]) == {"audio"}, "and then the answer, sentence by sentence"
    call = next(line for line in lines if line["kind"] == "call")
    assert (call["by"], call["phrase"], call["taken"], call["during"]) == ("phrase", "hey_jarvis", True, "sleeping")
    decision = next(line for line in lines if line["kind"] == "decision")
    assert (decision["to_nexus"], decision["why"], decision["did"]) == (True, "the first thing after a call", "order")
    assert "RAM" not in json.dumps(lines), "what was said is counted, not written"
    assert next(line for line in lines if line["kind"] == "heard")["words"] == 5
    found = summary(lines)
    assert found["calls"]["with_request"] == 1 and found["latency_ms"]["speech_end_to_voice"]["n"] == 1


async def test_what_was_not_for_nexus_is_recorded_as_such(room: Room, tmp_path: Path) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    room.assistant._recorder = Recorder(tmp_path, lambda: True, clock=room.clock)
    room.clock.now += 3
    await room.ask("I told her we would come on Sunday")
    heard, decision = (line for line in recorded(tmp_path) if line["kind"] in {"heard", "decision"})
    assert heard["text"] == "I told her we would come on Sunday", "in a trial the words are there to be judged"
    assert (decision["to_nexus"], decision["did"]) == (False, "nothing")


async def test_a_spoken_task_for_the_model_is_done_and_told_in_two_sentences(room: Room, home: Path) -> None:
    """Said aloud, a task that takes a model and a tool. That it begins is seen and not said. Only when it takes long
    does NEXUS say that it is still at it, once. Then the short of it."""
    from tests.fakes import ScriptedModel

    model = ScriptedModel(
        [("files.write", {"path": "Desktop/list.txt", "text": "milk\n"})],
        "I wrote the list on your desktop. It has one line. There is more I could say. And still more.",
    )
    model.slow = 0.3
    room.nexus.mind.model = model
    room.nexus.settings.update({"trust": "full"})
    await awake(room)

    async def time_passes() -> None:
        while True:
            room.clock.now += 0.2
            await asyncio.sleep(0.01)

    ticking = asyncio.create_task(time_passes())
    try:
        await room.ask("write a shopping list with milk on it and put it on my desktop")
    finally:
        ticking.cancel()
    assert (home / "Desktop" / "list.txt").read_text() == "milk\n"
    assert room.engine.spoken[1:] == ["One moment.", "I wrote the list on your desktop.", "It has one line."]
    assert "that will be read aloud" in model.asked[0][-1]["content"]


# -- an answer is said while it is still being written ------------------------------------------------------------


@pytest.fixture
async def talk(room: Room) -> AsyncIterator[Any]:
    """A room with a model that writes a word every few hundredths of a second, and a clock that goes on."""
    from tests.fakes import ScriptedModel

    model = ScriptedModel()
    model.pace = 0.03
    room.nexus.mind.model = model
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    room.engine.spoken.clear()  # the greeting

    async def time_passes() -> None:
        while True:
            room.clock.now += 0.05
            await asyncio.sleep(0.01)

    ticking = asyncio.create_task(time_passes())
    yield model
    ticking.cancel()


async def test_with_a_model_a_request_after_an_answer_needs_no_name(room: Room, talk: Any) -> None:
    talk.script = ["It is a way for two programs to talk."] * 9
    await room.ask("what is an API, would you say")
    for said in ("Make it shorter.", "And now in French, please, explain it to a child.", "Raconte-moi une histoire."):
        await room.ask(said)
        assert asked(room)[-1] == said
    before, spoken = asked(room), len(room.engine.spoken)
    for said in ("I told her we would come on Sunday.", "Look at that!", "On va manger."):
        await room.ask(said)
    assert (asked(room), len(room.engine.spoken)) == (before, spoken), "the room is not NEXUS"


async def test_the_answer_to_a_question_of_nexus_needs_no_name(room: Room, talk: Any) -> None:
    talk.script = ["Which of the two do you mean?", "Then it is the blue one."]
    await room.ask("which folder should I take, would you say")
    await room.ask("The one with my photos.")
    assert asked(room)[-1] == "The one with my photos."
    assert room.engine.spoken[-1] == "Then it is the blue one."
    await room.ask("The one with my photos, I told her.")
    assert len(asked(room)) == 2, "nothing was asked this time"


async def test_who_asks_and_asks_does_not_listen_to_a_television_for_ever(room: Room, talk: Any) -> None:
    talk.script = ["And what else?"] * 20
    await room.ask("what is an API, would you say")
    for number in range(8):
        await room.ask(f"The goal in minute {number} was a beauty.")
    assert len(asked(room)) == 1 + 5


async def test_the_city_is_asked_for_and_then_known(room: Room) -> None:
    await awake(room)
    await room.ask("what's the weather like?")
    assert " ".join(room.engine.spoken[-2:]) == "I do not know your city yet. Which one is it?"
    web: Any = room.nexus.box.web
    web.answers["https://geocoding-api.open-meteo.com/"] = '{"results": []}'
    await room.ask("Rabat.")
    assert asked(room) == ["what's the weather like?", "Rabat."]
    assert "No place called “Rabat” was found." in " ".join(room.engine.spoken)


async def test_the_weather_on_television_is_no_question(room: Room) -> None:
    await awake(room)
    await room.ask("what time is it?")
    for said in ("And now the weather for tomorrow.", "The weather in Rabat.", "Et maintenant, la météo de demain."):
        await room.ask(said)
    assert asked(room) == ["what time is it?"]
    await room.ask("Jarvis, the weather for tomorrow.")
    assert len(asked(room)) == 2


async def test_a_television_does_not_keep_the_conversation_going_for_ever(room: Room, talk: Any) -> None:
    talk.script = ["Yes."] * 20
    await room.ask("what is an API, would you say")
    lines = [
        f"Tell me the truth, number {number}." for number in ["one", "two", "three", "four", "five", "six", "seven"]
    ]
    for line in lines:
        await room.ask(line)
    assert asked(room)[1:] == lines[:5]
    await room.ask("Jarvis, tell me a story.")
    await room.ask("Tell me another one.")
    assert asked(room)[-2:] == ["tell me a story", "Tell me another one."], "its name begins a new count"


async def test_without_a_model_only_what_it_can_read_is_taken(room: Room) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    await room.ask("Make it shorter.")
    assert asked(room) == ["how much RAM is free?"]


async def test_the_first_sentence_is_said_before_the_second_is_written(room: Room, talk: Any) -> None:
    talk.script = ["Rabat is the capital of Morocco. " + "word " * 40 + "end."]
    at: list[int] = []
    sound = room.engine.sound

    async def counted(text: str, language: str) -> Any:
        at.append(talk.written)
        return await sound(text, language)

    room.engine.sound = counted  # type: ignore[method-assign]
    await room.ask("what is the capital of Morocco, would you know")
    said = [piece for piece in room.engine.spoken if piece != "On it."]
    assert said[0] == "Rabat is the capital of Morocco."
    assert at[0 if len(at) == len(said) else 1] < 12, "with most of the answer still to be written"
    assert " ".join(said).endswith("end."), "and the rest of it follows, once"
    assert " ".join(said).count("Rabat") == 1
    assert room.assistant.view.said.startswith("Rabat is the capital of Morocco. word")


async def test_what_is_said_ahead_and_the_answer_that_is_kept_are_the_same(room: Room, talk: Any) -> None:
    talk.script = ["**Two** things. First, call Mr. Alaoui on Monday. And this is not said aloud. Nor is this."]
    await room.ask("what should I think of before the exam, would you know")
    said = [piece for piece in room.engine.spoken if piece != "On it."]
    assert " ".join(said) == "Two things. First, call Mr. Alaoui on Monday."
    assert room.nexus.conversations.messages(room.assistant.view.conversation or "")[-1]["text"] == " ".join(said)


async def test_a_thought_on_the_way_to_a_tool_is_said_and_the_answer_after_it(
    room: Room, talk: Any, home: Path
) -> None:
    (home / "Documents").mkdir(exist_ok=True)
    thought = "I will look at your documents. Then I will tell you."
    talk.script = [[thought, ("files.list", {"path": "Documents"})], "There is nothing in them. That is all."]
    await room.ask("is there anything in my documents, would you say")
    said = [piece for piece in room.engine.spoken if piece != "On it."]
    assert " ".join(said) == "I will look at your documents. There is nothing in them. That is all."


async def test_over_a_change_that_failed_nothing_the_model_says_is_said_ahead(room: Room, talk: Any) -> None:
    write = [("files.write", {"path": "~/.ssh/config", "text": "x"})]
    talk.script = [write, "It is done. The file is written. Everything is fine.", "It is done. The file is written."]
    await room.ask("write a note about tea in the usual place, would you")
    aloud = " ".join(room.engine.spoken)
    assert "It is done" not in aloud and "did not work" in aloud


async def test_whoever_interrupts_an_answer_is_not_given_the_rest_of_it(room: Room, talk: Any) -> None:
    talk.script = ["The first thing is this. " + "word " * 60 + "end.", "Paris."]
    room.loudspeaker.takes = 0.4
    room.engine.next.append("tell me about something long, would you")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    while not any(piece.startswith("The first thing") for piece in room.engine.spoken):
        await asyncio.sleep(0.01)
    await room.until(Mode.SPEAKING)
    await room.hear(CALL)
    room.loudspeaker.takes = 0.0
    await room.ask("what is the capital of France, would you know")
    assert room.engine.spoken[-1] == "Paris."
    assert not any(piece.endswith("end.") for piece in room.engine.spoken)


# -- whose turn it is ---------------------------------------------------------------------------------------------
# With 0.7 a sentence ended after 0.6 s of silence, and while NEXUS thought or worked it heard only its name. Whoever
# looked for a word was cut off, and got an answer to half of a sentence.


@pytest.fixture
async def slow(room: Room) -> Any:
    """A conversation in which silence takes as long as it takes, and a model that needs a while for its answer."""
    from tests.fakes import ScriptedModel

    model = ScriptedModel()
    room.nexus.mind.model = model
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    room.engine.spoken.clear()
    # As the real detector: half a second without a voice, and what was said so far is read.
    room.engine.patience, room.engine.counts = 6, True
    room.assistant._session = None  # it listens already, with a detector that is not like that yet
    await room.quiet(0.6)
    return model


async def says(room: Room, text: str, ending: float, silence: float, kind: int = SPEECH) -> None:
    """Speak, and be silent. `text` is all that is read by then, and `ending` how it sounds."""
    room.engine.next.append(text)
    room.engine.endings.append(ending)
    await room.hear(*[kind] * 10)
    await room.quiet(silence)
    await room.settle()


async def test_a_pause_does_not_end_a_sentence(room: Room, slow: Any) -> None:
    await says(room, "open", 0.1, 1.6)
    assert (room.mode, asked(room)) == (Mode.HEARING, []), "nothing is done with half of a sentence"
    assert room.assistant.view.heard == "open", "and what was heard so far can be read"
    await says(room, "open Chrome", 0.95, 1.0)
    await room.answered()
    assert (asked(room), room.nexus.box.host.opened) == (["open Chrome"], ["google chrome"])


@pytest.mark.parametrize(
    ("first", "whole", "rest", "is_asked"),
    [
        # The hearing gave up after the pause, in one of twenty sentences.
        ("open Chrome and", "open Chrome and", "open Notepad", "open Chrome and open Notepad"),
        ("tell me about", "tell me", "the history of Rabat", "tell me the history of Rabat"),
        ("open", "", "open Notepad", "open Notepad"),
        # What it had written of it already is not written twice.
        ("tell me about the history", "about the history of Rabat", "history of Rabat", "about the history of Rabat"),
    ],
)
async def test_what_comes_after_a_pause_is_heard(
    room: Room, slow: Any, first: str, whole: str, rest: str, is_asked: str
) -> None:
    slow.script = ["Here it is."]
    await says(room, first, 0.1, 1.0)
    room.engine.next += [whole, rest]
    room.engine.endings.append(0.95)
    await room.hear(*[SPEECH] * 10)
    await room.quiet(1.0)
    await room.settle()
    await room.answered()
    assert asked(room) == [is_asked] and room.engine.next == []


async def test_what_is_said_right_after_its_own_words_is_no_echo(room: Room) -> None:
    """NEXUS stopped for its own “in the cart”, and somebody asked what is on the screen. All of it was taken for its own words,
    and it went on talking. Found on Windows, with a loudspeaker that plays into the microphone."""
    await speaking(room)
    room.assistant._voiced.append((room.clock.now, in_figures("It is in the cart.")))
    room.engine.may_end.clear()  # nobody waits until the first part has been read
    await room.hear(*[SPEECH] * 6, 0)
    await room.hear(*[SPEECH] * 6, 0)
    room.engine.next += ["in the cart.", "how much RAM is free?"]
    room.loudspeaker.takes = 0.0
    room.engine.may_end.set()
    await room.settle()
    await room.quiet(1.0)
    await room.answered()
    assert asked(room)[-1] == "how much RAM is free?"


@pytest.mark.parametrize(
    ("text", "ending", "taken"),
    [
        ("open Chrome", 0.95, 0.9),  # a whole order in a voice that comes to its end
        ("open Chrome", 0.6, 0.9),
        ("open Chrome", 0.1, 1.3),  # a voice that hangs, though the order is whole
        ("open Chrome and", 0.95, 2.9),  # nobody ends with “and”
        ("create a folder", 0.95, 2.9),  # an order that does not say yet what it is about
        ("open Chrome, safi", 0.1, 0.6),  # “safi”: I am done
        ("stop", 0.1, 0.6),  # a word for NEXUS itself needs no patience
        ("tell me about the history of", 0.95, 2.9),
        ("tell me about the history of Rabat", 0.95, 0.9),
        ("tell me about the history of Rabat", 0.2, 1.3),
        ("and then I would like to see the other one", 0.2, 2.3),
    ],
)
async def test_how_long_the_silence_has_to_be(room: Room, slow: Any, text: str, ending: float, taken: float) -> None:
    slow.script = ["Rabat is old."]
    room.engine.next.append(text)
    room.engine.endings.append(ending)
    await room.hear(*[SPEECH] * 10)
    if taken > 0.7:
        await room.quiet(taken - 0.2)
        await room.settle()
        assert room.assistant._sentence is not None, "it still waits"
        await room.quiet(0.2)
    else:
        await room.quiet(taken)
    await room.answered()
    assert not any("safi" in line for line in asked(room))
    assert text == "stop" or len(asked(room)) == 1


async def test_who_goes_on_after_nexus_began_to_think_has_asked_one_question(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 3.0, [lambda turns: "Toubkal." if "Morocco" in turns[-1]["content"] else "Everest."]
    await says(room, "what is the highest mountain", 0.95, 1.0)
    assert (room.mode, asked(room)) == (Mode.THINKING, ["what is the highest mountain"])
    await says(room, "what is the highest mountain in Morocco", 0.95, 1.0)
    await room.answered()
    assert asked(room) == ["what is the highest mountain in Morocco"], "one line, with all of it"
    assert room.engine.spoken == ["Toubkal."], "and one answer"
    lines = room.nexus.conversations.messages(room.assistant.view.conversation or "")
    assert [line["role"] for line in lines] == ["user", "nexus"], "nothing is left of the half that was taken back"


async def test_an_answer_to_half_of_a_sentence_leaves_with_it(room: Room, slow: Any) -> None:
    """No model is asked here: what was understood of the first half was a question of its own, and was answered."""
    room.nexus.mind.model = None
    room.engine.making = 1.5  # it still looks for its voice when the user goes on
    await says(room, "how much RAM is free", 0.95, 1.0)
    assert room.mode is Mode.THINKING
    await says(room, "how much RAM is free and open Spotify", 0.95, 1.0)
    await room.answered()
    lines = room.nexus.conversations.messages(room.assistant.view.conversation or "")
    assert [line["role"] for line in lines if line["text"]] == ["user", "nexus"]
    assert lines[0]["text"] == "how much RAM is free and open Spotify"
    assert room.nexus.box.host.opened == ["spotify"] and "Spotify" in room.assistant.view.said


async def test_what_somebody_else_says_meanwhile_is_not_the_other_half(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 3.0, ["Mount Everest."]
    await says(room, "what is the highest mountain", 0.95, 1.0)
    await says(room, "what is the highest mountain and now the news", 0.95, 1.0, FAR)
    await room.answered()
    assert (asked(room), room.engine.spoken) == (["what is the highest mountain"], ["Mount Everest."])


async def test_a_word_for_nexus_itself_has_no_other_half(room: Room, slow: Any) -> None:
    room.engine.making = 1.5  # it still looks for its voice when the user goes on
    await says(room, "speak louder", 0.95, 0.6)
    assert room.mode is Mode.THINKING
    await says(room, "open Chrome", 0.95, 0.9)
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"] and asked(room) == ["open Chrome"]


async def test_after_something_was_done_what_follows_is_the_next_order(room: Room, slow: Any) -> None:
    await says(room, "open Chrome", 0.95, 0.9)
    await room.answered()
    await room.quiet(0.6)
    await says(room, "open Spotify", 0.95, 0.9)
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome", "spotify"]
    assert asked(room) == ["open Chrome", "open Spotify"]


async def test_it_hears_the_next_order_while_it_works_and_tells_both(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 3.0, ["Rabat was founded in the twelfth century."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    assert room.mode is Mode.THINKING
    room.clock.now += 5  # the sentence is long over
    await says(room, "open Chrome", 0.95, 0.9)
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]
    assert asked(room) == ["tell me about the history of Rabat", "open Chrome"], "no name was needed for it"
    assert room.engine.spoken[-1] == "Rabat was founded in the twelfth century.", "and the work went on"
    assert room.engine.spoken[0] == "Done." and "Chrome" in room.engine.spoken[1]


async def test_stop_ends_what_it_is_doing_without_its_name(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 30.0, ["Never."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    assert room.nexus.runner.active
    await says(room, "stop", 0.95, 0.6)
    await room.answered()
    assert not room.nexus.runner.active and room.mode is Mode.LISTENING
    assert "Never." not in room.engine.spoken


async def test_stop_right_after_an_order_is_no_other_half_of_it(room: Room, slow: Any) -> None:
    """The hearing reads both together, because whoever goes on is heard with everything they have said."""
    slow.slow, slow.script = 30.0, ["Never."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    assert room.nexus.runner.active
    await says(room, "Tell me about the history of Rabat. Stop.", 0.95, 0.6)
    await room.answered()
    assert not room.nexus.runner.active and asked(room) == ["tell me about the history of Rabat"]


async def test_called_while_it_works_it_says_so_and_works_on(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 3.0, ["Rabat was founded in the twelfth century."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    room.clock.now += 5
    shown = summons(room)
    await says(room, "Jarvis?", 0.95, 0.6)
    assert summons(room) == shown + 1
    await room.answered()
    assert room.engine.spoken == ["One moment.", "Rabat was founded in the twelfth century."]
    assert asked(room) == ["tell me about the history of Rabat"]


async def test_an_answer_waits_while_the_user_is_speaking(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 0.3, ["Rabat was founded in the twelfth century."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    room.clock.now += 5
    await room.hear(SPEECH, SPEECH)
    assert room.mode is Mode.HEARING
    await asyncio.sleep(0.6)
    assert room.nexus.operator.busy is False and room.engine.spoken[1:] == [], "it is ready"
    assert room.mode is Mode.HEARING and not room.loudspeaker.played[1:], "and nobody is spoken over"
    room.engine.next.append("I told her we would come on Sunday")
    await room.quiet(3.0)
    await room.answered()
    assert room.engine.spoken == ["Rabat was founded in the twelfth century."]
    assert len(asked(room)) == 1, "what was said to somebody else is let go"


async def test_told_to_wait_it_waits(room: Room, slow: Any) -> None:
    slow.slow, slow.script = 0.3, ["Rabat was founded in the twelfth century."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    room.clock.now += 5
    await says(room, "wait", 0.95, 0.6)
    await asyncio.sleep(0.6)
    assert len(room.loudspeaker.played) == 1, "only the greeting so far"
    room.clock.now += 9
    await room.answered()
    assert room.assistant.view.said == "Rabat was founded in the twelfth century."


@pytest.mark.parametrize(
    "said", ["open Chrome, Jarvis", "Can you, Jarvis, open Chrome", "She left. Hey Jarvis, open Chrome"]
)
async def test_its_name_may_stand_anywhere_in_a_sentence(room: Room, slow: Any, said: str) -> None:
    room.engine.next.append(said)
    room.engine.endings.append(0.95)
    await room.hear(*[SPEECH] * 8, CALL, *[SPEECH] * 2)
    assert room.mode is Mode.HEARING, "nothing of the sentence is lost"
    await room.quiet(1.0)
    await room.answered()
    assert room.nexus.box.host.opened == ["google chrome"]
    assert not any("need" in text for text in room.engine.spoken)


async def test_nobody_waits_for_a_room_that_is_never_silent(room: Room, slow: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr("nexus.voice.assistant._YIELDS", 0.3)
    slow.slow, slow.script = 0.1, ["Rabat was founded in the twelfth century."]
    await says(room, "tell me about the history of Rabat", 0.95, 1.0)
    room.clock.now += 5
    await room.hear(SPEECH, SPEECH)
    async with asyncio.timeout(10):
        while room.assistant.view.said != "Rabat was founded in the twelfth century.":
            await room.hear(SPEECH)
    assert room.engine.spoken == ["Rabat was founded in the twelfth century."]


async def test_cancel_that_takes_back_what_was_just_done(room: Room, home: Path) -> None:
    """Said while nothing goes on any more, it was heard and nothing came of it."""
    room.nexus.settings.update({"trust": "full", "trust_chosen": True})
    (home / "Documents").mkdir(exist_ok=True)
    await awake(room)
    for name in ("Trips", "Bills"):
        await room.ask(f"make a folder called {name} in my documents")
        assert (home / "Documents" / name).is_dir()
    await room.ask("cancel that")
    assert not (home / "Documents" / "Bills").exists() and (home / "Documents" / "Trips").is_dir()
    assert room.engine.spoken[-1].startswith("Undone.")


# -- a sentence that is heard while it is made ----------------------------------------------------------


def in_parts(room: Room, monkeypatch: pytest.MonkeyPatch, *sounds: float) -> list[asyncio.Event]:
    """The voice makes each sentence in parts of so many seconds, and each part when the test says so."""
    may = [asyncio.Event() for _ in sounds]

    async def say(text: str, language: str) -> AsyncIterator[tuple[np.ndarray, int]]:
        room.engine.spoken.append(text)
        for seconds, event in zip(sounds, may, strict=True):
            await event.wait()
            yield np.full(int(RATE * seconds), 0.2, np.float32), RATE

    monkeypatch.setattr(room.engine, "say", say)
    return may


async def test_the_beginning_of_a_sentence_is_heard_while_the_rest_is_made(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    await awake(room)
    may = in_parts(room, monkeypatch, 0.3, 0.3, 0.2)
    room.loudspeaker.takes, room.loudspeaker.played = None, []
    room.assistant._begin(room.assistant._speak("Good evening, sir.", Language.ENGLISH))
    await room.settle()
    assert room.mode is not Mode.SPEAKING, "nothing is there yet"
    may[0].set()
    await room.until(Mode.SPEAKING)
    assert room.assistant.view.said == "Good evening, sir." and len(room.loudspeaker.played) == 1
    may[1].set()
    await room.settle()
    may[2].set()
    await room.settle()
    await asyncio.wait_for(asyncio.wait([room.assistant._turn]), 5)  # type: ignore[list-item]
    assert [seconds for _, seconds in room.loudspeaker.played] == [0.3, 0.3, 0.2]
    assert room.loudspeaker.followed == 2, "without a gap"


async def test_a_part_that_comes_too_late_is_still_said(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    await awake(room)
    may = in_parts(room, monkeypatch, 0.1, 0.1)
    room.loudspeaker.takes, room.loudspeaker.played = None, []
    room.assistant._begin(room.assistant._speak("Good evening, sir.", Language.ENGLISH))
    may[0].set()
    await room.until(Mode.SPEAKING)
    await asyncio.sleep(0.25)
    assert room.mode is Mode.SPEAKING, "it is not over"
    may[1].set()
    await asyncio.wait_for(asyncio.wait([room.assistant._turn]), 5)  # type: ignore[list-item]
    assert len(room.loudspeaker.played) == 2 and room.loudspeaker.followed == 0


async def test_a_noise_over_it_stops_it_and_then_all_of_the_rest_is_said(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    await awake(room)
    may = in_parts(room, monkeypatch, 2.0, 2.0, 1.0)
    room.loudspeaker.takes, room.loudspeaker.played = 60.0, []
    room.assistant._begin(room.assistant._speak("Good evening, sir. All is well.", Language.ENGLISH))
    may[0].set()
    may[1].set()
    await room.until(Mode.SPEAKING)
    await room.settle()
    room.clock.now += 2.5
    await room.hear(CLAPS)
    assert room.mode is Mode.HEARING and room.loudspeaker.stopped == 1
    may[2].set()  # it is made meanwhile
    await room.quiet(1.4)
    await room.settle()
    assert room.mode is Mode.SPEAKING and room.loudspeaker.playing
    again = [seconds for _, seconds in room.loudspeaker.played[1:]]
    assert 2.4 < sum(again) < 3.3, "from a little before where it was stopped to the end"


async def test_stop_in_the_middle_of_the_making_is_the_end(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    await awake(room)
    may = in_parts(room, monkeypatch, 1.0, 1.0)
    room.loudspeaker.takes, room.loudspeaker.played = 60.0, []
    room.assistant._begin(room.assistant._speak("Good evening, sir.", Language.ENGLISH))
    may[0].set()
    await room.until(Mode.SPEAKING)
    await over_it(room, "stop")
    may[1].set()
    await room.settle()
    assert room.mode is Mode.LISTENING and len(room.loudspeaker.played) == 1 and not room.loudspeaker.playing
