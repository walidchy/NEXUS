"""The voice loop from the first call to going back to sleep, with a pretend room and a clock the test moves."""

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import numpy as np
import pytest

from nexus.bootstrap import Nexus
from nexus.infrastructure.sound import BLOCK, RATE
from nexus.voice.assistant import Assistant, Mode, envelope, sentences
from nexus.voice.engine import Heard as Understood
from nexus.voice.wake import Heard
from tests.fake_sound import FakeLoudspeaker, FakeMicrophone

CALL, CLAPS, SPEECH = 900, 500, 300  # the loudness of a block says what it is


def block(kind: int, count: int = 1) -> np.ndarray:
    return np.full(BLOCK * count, kind, np.int16)


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Detector:
    """Hears a phrase, or claps, in a block of the agreed loudness."""

    def __init__(self, kind: int) -> None:
        self.kind, self.own = kind, []

    def forget(self) -> None: ...

    def hear(self, sound: np.ndarray) -> Any:
        if int(np.abs(sound).max()) != self.kind:
            return None
        return Heard("hey_jarvis", 0.97) if self.kind == CALL else True

    def where(self, sound: np.ndarray, offset: float = 0.0) -> list[tuple[float, float]]:
        return self.own


class FakeSession:
    def __init__(self) -> None:
        self.speech, self.said = False, []

    def feed(self, data: bytes) -> tuple[bool | None, list[np.ndarray]]:
        sound = np.frombuffer(data, np.int16)
        speech = int(np.abs(sound).max()) == SPEECH
        if speech:
            self.said.append(sound.astype(np.float32))
        change, self.speech = (speech if speech != self.speech else None), speech
        finished = [np.concatenate(self.said)] if change is False else []
        return change, finished


class FakeEngine:
    def __init__(self) -> None:
        self.next: list[str] = []
        self.ears = self.voice = True
        self.spoken: list[str] = []
        self.released = self.warmed = 0

    def status(self) -> dict[str, Any]:
        return {"available": True, "ears": self.ears, "voice": self.voice}

    def session(self, mode: str) -> FakeSession:
        return FakeSession()

    def warm(self) -> None:
        self.warmed += 1

    def release(self) -> None:
        self.released += 1

    async def transcribe(self, samples: np.ndarray) -> Understood:
        return Understood(self.next.pop(0) if self.next else "", "en", len(samples) / RATE)

    async def sound(self, text: str, language: str) -> tuple[np.ndarray, int]:
        self.spoken.append(text)
        return np.zeros(RATE // 10, np.float32), RATE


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
        self.microphone, self.loudspeaker, self.engine, self.shell = (
            FakeMicrophone(),
            FakeLoudspeaker(),
            FakeEngine(),
            Lines(),
        )
        self.listener, self.claps = Detector(CALL), Detector(CLAPS)
        self.engine.reads = nexus.operator.reads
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
        """One block after the other, 80 ms apart on the clock of the test."""
        for kind in kinds:
            self.clock.now += BLOCK / RATE
            await self.microphone.say(block(kind))
            while not self.assistant._blocks.empty():
                await asyncio.sleep(0.001)
            await asyncio.sleep(0.004)

    async def quiet(self, seconds: float) -> None:
        await self.hear(*[0] * round(seconds * RATE / BLOCK))

    async def until(self, *modes: Mode) -> None:
        async with asyncio.timeout(5):
            while self.mode not in modes:
                await asyncio.sleep(0.005)

    async def ask(self, text: str) -> None:
        """Say something and wait for the answer to end."""
        await self.until(Mode.LISTENING)  # a person waits for NEXUS to finish its sentence
        self.engine.next.append(text)
        await self.quiet(0.5)  # the room is still full of the last answer
        before = self.assistant._turn
        await self.hear(SPEECH, SPEECH, SPEECH, 0)
        async with asyncio.timeout(30):  # stopping a program takes Windows a few seconds
            # On a slow computer the sentence is still being looked at when the last block has been given.
            while (turn := self.assistant._turn) is before or (turn and not turn.done()):
                await asyncio.sleep(0.005)
        await self.settle()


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
    assert room.shell.did("summon") == [("overlay",)]
    assert len(room.loudspeaker.played) == 1, "a chime, at once"
    await room.quiet(1)
    await room.until(Mode.SPEAKING, Mode.LISTENING)
    await room.until(Mode.LISTENING)
    assert "Walid" in " ".join(room.engine.spoken)
    assert room.engine.warmed == 1, "the large model is read while NEXUS greets"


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


async def test_the_conversation_goes_on_without_the_wake_phrase(room: Room) -> None:
    await awake(room)
    await room.set(follow_up_seconds=8, keep_listening=False)
    await room.ask("why is my computer slow?")
    first = room.assistant.view.conversation
    assert room.mode is Mode.LISTENING
    await room.ask("how much RAM is free?")
    assert room.assistant.view.conversation == first
    asked = [m["text"] for m in room.nexus.conversations.messages(first or "") if m["role"] == "user"]
    assert asked == ["why is my computer slow?", "how much RAM is free?"]
    await room.quiet(9)
    assert room.mode is Mode.SLEEPING, "and rests when nobody speaks any more"
    assert room.shell.did("dismiss") == [()]


def asked(room: Room) -> list[str]:
    chat = room.assistant.view.conversation or ""
    return [message["text"] for message in room.nexus.conversations.messages(chat) if message["role"] == "user"]


async def test_once_called_it_listens_until_it_is_told_to_sleep(room: Room) -> None:
    """The way it comes: one call, and NEXUS is there for the rest of the day."""
    await awake(room)
    assert room.assistant.view.staying
    await room.ask("how much RAM is free?")
    room.clock.now += 3600
    await room.quiet(1)
    assert room.mode is Mode.LISTENING
    await room.ask("how much RAM is free?")
    assert asked(room) == ["how much RAM is free?", "how much RAM is free?"], "no name was needed"
    await room.ask("Go to sleep.")
    assert room.mode is Mode.SLEEPING
    room.clock.now += 3600
    await room.quiet(1)
    assert room.mode is Mode.SLEEPING, "and it waits for its name again"


async def test_a_conversation_can_be_set_to_end_by_itself_after_a_minute(room: Room) -> None:
    await awake(room)
    await room.set(keep_listening=False)
    await room.ask("how much RAM is free?")
    room.clock.now += 50
    await room.quiet(1)
    assert room.mode is Mode.LISTENING, "no name is needed for what comes next"
    room.clock.now += 10
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING


async def test_soon_after_an_answer_whatever_is_said_is_for_nexus(room: Room) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    spoken = len(room.engine.spoken)
    room.clock.now += 5
    await room.ask("I told her we would come on Sunday")
    assert len(room.engine.spoken) > spoken, "it says that it did not understand"
    assert asked(room)[-1] == "I told her we would come on Sunday"


async def test_what_is_said_in_the_room_later_is_not_taken_for_an_order(room: Room) -> None:
    """A minute of listening hears the television and the people in the room too. They are not talking to NEXUS."""
    await awake(room)
    await room.set(keep_listening=False)
    await room.ask("how much RAM is free?")
    spoken, shown = len(room.engine.spoken), room.assistant.view.heard
    room.clock.now += 20
    await room.ask("I told her we would come on Sunday")
    assert room.mode is Mode.LISTENING
    assert len(room.engine.spoken) == spoken, "nothing is answered"
    assert room.assistant.view.heard == shown, "nothing of it is shown"
    assert asked(room) == ["how much RAM is free?"], "and nothing of it is kept"
    room.clock.now += 41
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING, "it did not make the conversation longer either"


@pytest.mark.parametrize("said", ["why is my computer slow?", "Jarvis, what is that again?", "Stop talking."])
async def test_an_order_its_name_or_a_word_for_nexus_is_heard_all_through_the_conversation(
    room: Room, said: str
) -> None:
    await awake(room)
    await room.ask("how much RAM is free?")
    spoken = len(room.engine.spoken)
    room.clock.now += 40
    await room.ask(said)
    assert (len(room.engine.spoken) > spoken) == (said != "Stop talking."), "be quiet is answered with silence"
    room.clock.now += 40
    await room.quiet(0.5)
    assert room.mode is Mode.LISTENING, "what was said to NEXUS keeps the conversation going"


async def test_keep_listening_ends_only_with_go_to_sleep(room: Room) -> None:
    await awake(room)
    await room.set(keep_listening=False)
    await room.ask("Keep listening.")
    assert "keep listening" in room.engine.spoken[-1]
    assert room.assistant.view.staying
    room.clock.now += 900
    await room.quiet(1)
    assert room.mode is Mode.LISTENING
    assert room.engine.released == 1, "the large models do not stay in the memory for a silent room"
    await room.ask("how much RAM is free?")
    assert asked(room) == ["how much RAM is free?"]
    await room.ask("Go to sleep.")
    assert (room.mode, room.assistant.view.staying) == (Mode.SLEEPING, False)
    room.clock.now += 5
    await room.hear(CALL)
    await room.quiet(1)
    await room.until(Mode.LISTENING)
    room.clock.now += 70
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING, "it was said for that conversation, not for every one"


async def test_the_conversation_can_be_set_to_stay_open(room: Room) -> None:
    await room.set(keep_listening=True)
    await awake(room)
    assert room.assistant.view.staying
    room.clock.now += 900
    await room.quiet(1)
    assert room.mode is Mode.LISTENING
    await room.set(keep_listening=False)
    await room.quiet(0.5)
    assert room.mode is Mode.SLEEPING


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


async def test_a_second_call_right_after_the_first_is_not_heard(room: Room) -> None:
    await room.set(microphone=True, wake_word=True, wake_cooldown=10)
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

    room.engine.session = lambda mode: Slow()  # type: ignore[method-assign]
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
    await room.set(wake_sensitivity=0.7)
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


async def test_the_user_can_speak_over_nexus(room: Room) -> None:
    await awake(room)
    room.loudspeaker.takes = 30
    room.engine.next.append("why is my computer slow?")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.hear(0, CALL)
    assert room.mode is Mode.LISTENING
    assert room.loudspeaker.stopped


async def test_its_own_voice_does_not_wake_it(room: Room) -> None:
    await awake(room)
    room.loudspeaker.takes = 30
    room.listener.own = [(0.0, 5.0)]  # what it is about to say sounds like its name
    room.engine.next.append("why is my computer slow?")
    await room.quiet(0.5)
    await room.hear(SPEECH, SPEECH, 0)
    await room.until(Mode.SPEAKING)
    await room.settle()
    await room.hear(CALL, 0, CALL)
    assert room.mode is Mode.SPEAKING, "the loudspeaker said it, nobody called"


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
    assert "permission" in room.engine.spoken[-1]
    assert "backend" in room.engine.spoken[-1]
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
    return room.engine.spoken[-1]


async def test_what_is_asked_for_is_done_without_a_question_once_the_user_chose_so(room: Room, shop: str) -> None:
    room.nexus.settings.update({"trust": "trusted"})
    await awake(room)
    await room.ask("start the backend of shop")
    async with asyncio.timeout(20):
        while room.nexus.operator.busy:
            await asyncio.sleep(0.05)
    assert not room.assistant.view.asking
    assert [run.view().state for run in room.nexus.supervisor.runs] == ["running"]
    await room.nexus.operator.halt()


async def test_closing_a_program_is_asked_aloud_and_a_spoken_yes_is_enough(room: Room) -> None:
    room.nexus.settings.update({"trust": "trusted"})
    await awake(room)
    question = await said_and_asked(room, "close frobnicator")
    assert "permission" in question, "it cannot be undone, so this one is still asked"
    assert "screen" not in question, "and no click is needed for it"
    await room.ask("Yes.")
    assert not room.assistant.view.asking
    assert "not running" in " ".join(room.engine.spoken[-2:]), "it went to do it, and found no such program"


async def test_with_every_permission_given_a_program_is_closed_at_once(room: Room) -> None:
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    await room.ask("close frobnicator")
    assert not room.assistant.view.asking
    assert "not running" in " ".join(room.engine.spoken[-2:])


async def test_an_order_heard_without_its_name_is_asked_before_it_changes_anything(room: Room) -> None:
    """NEXUS goes on listening, so it hears the room. What nobody said to it may not close or change anything."""
    room.nexus.settings.update({"trust": "full"})
    await awake(room)
    await room.ask("how much RAM is free?")
    room.clock.now += 20  # past the moment in which whatever is said is meant for NEXUS
    question = await said_and_asked(room, "close frobnicator")
    assert "permission" in question
    await room.ask("No.")
    assert not room.nexus.runner.active
    room.clock.now += 20
    await room.ask("Jarvis, close frobnicator")
    assert not room.assistant.view.asking, "said to NEXUS by its name, it is an order like any other"
    assert "not running" in " ".join(room.engine.spoken[-2:])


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


async def test_a_trial_counts_and_does_not_wake(room: Room) -> None:
    await room.set(microphone=True, wake_word=True)
    await room.assistant.begin_trial()
    await room.hear(CALL, 0, CALL, CLAPS, 0)
    assert room.mode is Mode.SLEEPING
    found = await room.assistant.end_trial()
    assert found is not None
    assert (found.phrases, found.claps) == ({"hey_jarvis": 2}, 1)
    await room.hear(CALL)
    assert room.mode is Mode.LISTENING


def test_an_answer_is_spoken_in_short_pieces() -> None:
    text = "Done. PostgreSQL answers on port 5432. The backend of Sentinel AI answers on port 8000, as it should. Bye."
    pieces = sentences(text)
    assert " ".join(pieces) == text
    assert len(pieces) == 3


def test_the_levels_follow_the_sound() -> None:
    time = np.arange(RATE) / RATE
    low, high = (envelope(0.4 * np.sin(2 * np.pi * hertz * time), RATE) for hertz in (200, 3000))
    assert len(low) == 25
    assert np.argmax(low[5]) < np.argmax(high[5])
    assert max(max(row) for row in envelope(np.zeros(RATE, np.float32), RATE)) == 0
