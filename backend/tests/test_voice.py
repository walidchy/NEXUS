"""Hearing and speaking. The models themselves are tested only where they are installed."""

import io
import os
import re
import wave
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from nexus.application.say import PHRASES
from nexus.bootstrap import Nexus
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.types import Verb
from nexus.voice import engine
from nexus.voice.darija import _LOANS, in_arabic_script
from nexus.voice.engine import PEOPLE, Heard, Session, VoiceError, after_wake_word, spoken, to_wav


@pytest.mark.parametrize(
    ("heard", "order", "called"),
    [
        ("Nexus, prepare Sentinel AI", "prepare Sentinel AI", "yes"),
        ("Hey Nexus. Open Chrome!", "Open Chrome", "yes"),
        ("Next us, why is my computer slow?", "why is my computer slow", "yes"),
        ("Nexis démarre Docker", "démarre Docker", "yes"),
        ("Nexus.", "", "yes"),
        ("Next is start Docker.", "start Docker", "maybe"),
        ("Next, stop the backend", "stop the backend", "maybe"),
        ("Which process is using port 3000?", "", "no"),
        ("The next user should wait", "", "no"),
        ("", "", "no"),
    ],
)
def test_the_wake_word_is_found_and_removed(heard: str, order: str, called: str) -> None:
    assert after_wake_word(heard) == (order, called)


@pytest.mark.parametrize(
    "noise", ["Thank you.", "[Music]", "(wind)", "...", "Merci d'avoir regardé cette vidéo !", "♪♪"]
)
def test_what_is_invented_from_silence_is_dropped(noise: str) -> None:
    assert engine._clean(noise) == ""


def test_signs_are_written_as_words_before_they_are_said() -> None:
    assert spoken("Memory is at 91%, Chrome uses 4.2 GB [1].", "en") == (
        "Memory is at 91 percent, Chrome uses 4 point 2 gigabytes ."
    )
    assert spoken("PostgreSQL répond sur le port 5432.", "fr") == "Postgres répond sur le port 54 32."
    assert spoken("Port 3000 is free. See https://example.com/a?b=1", "en") == "Port 3000 is free. See a link"


def test_darija_is_respelled_so_its_digits_are_not_read_as_numbers() -> None:
    assert in_arabic_script("wakha, ghadi n7el lik lmochrou3 dyalk daba.") == "واخا، غادي نحل ليك لموشروع ديالك دابا."
    # Names, French words and real numbers stay.
    assert in_arabic_script("Sentinel AI khddam f port 5432") == "Sentinel AI خدام ف port 5432"
    assert in_arabic_script("Nsifet facture l corbeille").endswith("corbeille")


def test_no_answer_in_darija_opens_with_a_word_the_voice_would_take_for_a_name() -> None:
    names = {"nexus", "ram", "réseau", "{"}
    for key, (_, _, darija) in PHRASES.items():
        for sentence in re.split(r"(?<=[.!?]) ", darija):
            first = in_arabic_script(sentence).split()[0].strip(".,").lower() if sentence.split() else ""
            assert not re.match(r"[a-z]", first) or first in names | _LOANS, f"{key}: {sentence}"


class FakeDetector:
    """Hears speech while the sound is loud, and closes the sentence when it stops."""

    def __init__(self) -> None:
        self.open: list[np.ndarray] = []
        self.done: deque[SimpleNamespace] = deque()
        self.seen, self.last = 0, None

    def accept_waveform(self, samples: np.ndarray) -> None:
        self.seen += len(samples)
        self.last = samples
        if np.abs(samples).max() > 0.1:
            self.open.append(samples)
        elif self.open:
            self.flush()

    def flush(self) -> None:
        if self.open:
            sound = np.concatenate(self.open)
            quiet = 0 if self.open[-1] is self.last else 512
            self.done.append(SimpleNamespace(samples=sound, start=self.seen - quiet - len(sound)))
            self.open = []

    def is_speech_detected(self) -> bool:
        return bool(self.open)

    def empty(self) -> bool:
        return not self.done

    @property
    def front(self) -> SimpleNamespace:
        return self.done[0]

    def pop(self) -> None:
        self.done.popleft()


class FakeEngine:
    """Hears one line after the other. A line is an order when it is in `orders`."""

    def __init__(self, *lines: str, orders: tuple[str, ...] = ()) -> None:
        self.lines = deque(lines)
        self.reads = lambda text: text in orders

    async def transcribe(self, samples: np.ndarray) -> Heard:
        return Heard(self.lines.popleft(), "en", round(len(samples) / 16_000, 2))


def pcm(seconds: float, level: int) -> bytes:
    return np.full(int(16_000 * seconds), level, dtype=np.int16).tobytes()


async def test_a_session_says_when_speech_begins_and_ends() -> None:
    session = Session(FakeEngine("open chrome", orders=("open chrome",)), FakeDetector(), "push")  # type: ignore[arg-type]
    assert session.feed(pcm(0.2, 0)) == (None, [])
    began, finished = session.feed(pcm(0.5, 9000))
    assert began is True and finished == []
    ended, finished = session.feed(pcm(0.3, 0))
    assert ended is False and len(finished) == 1
    heard, woke = await session.understand(finished[0])
    assert heard is not None and heard.text == "open chrome" and not woke


async def test_an_utterance_keeps_the_moment_before_it() -> None:
    """The detector is late by a few hundredths of a second, which is a whole consonant."""
    session = Session(FakeEngine(), FakeDetector(), "wake")  # type: ignore[arg-type]
    session.feed(pcm(1.024, 100))
    session.feed(pcm(0.512, 9000))
    _, finished = session.feed(pcm(0.512, 0))
    before = finished[0][: int(16_000 * 0.4)]
    assert np.allclose(before, 100 / 32768)
    assert len(finished[0]) >= int(16_000 * 0.9)


async def test_letting_go_of_the_button_ends_the_order() -> None:
    session = Session(FakeEngine("stop"), FakeDetector(), "push")  # type: ignore[arg-type]
    session.feed(pcm(0.5, 9000))
    assert len(session.flush()) == 1


SOUND = np.zeros(1600, dtype=np.float32)


async def test_without_its_name_nexus_does_not_act_and_after_it_listens_once() -> None:
    hearing = FakeEngine("so I told him to stop", "Nexus", "open chrome", "close the door")
    session = Session(hearing, FakeDetector(), "wake")  # type: ignore[arg-type]
    assert await session.understand(SOUND) == (None, False)
    assert await session.understand(SOUND) == (None, True)
    heard, _ = await session.understand(SOUND)
    assert heard is not None
    assert heard.text == "open chrome"
    assert await session.understand(SOUND) == (None, False)


async def test_a_doubtful_name_counts_only_before_a_clear_order() -> None:
    hearing = FakeEngine("Next, stop Docker", "Next, open the door", orders=("stop Docker",))
    session = Session(hearing, FakeDetector(), "wake")  # type: ignore[arg-type]
    heard, _ = await session.understand(SOUND)
    assert heard is not None
    assert heard.text == "stop Docker"
    assert await session.understand(SOUND) == (None, False)


async def test_the_name_is_forgotten_after_a_while() -> None:
    session = Session(FakeEngine("Nexus", "open chrome"), FakeDetector(), "wake")  # type: ignore[arg-type]
    await session.understand(SOUND)
    session.feed(pcm(9, 0))
    assert await session.understand(SOUND) == (None, False)


def test_the_sound_file_is_a_plain_wave() -> None:
    with wave.open(io.BytesIO(to_wav(np.array([0, 0.5, 2.0], dtype=np.float32), 44_100))) as file:
        assert (file.getnchannels(), file.getframerate(), file.getnframes()) == (1, 44_100, 3)
        assert np.frombuffer(file.readframes(3), np.int16)[2] == 32767


async def test_what_is_not_installed_is_said_plainly(nexus: Nexus) -> None:
    status = nexus.voice.status()
    assert status["ears"] is False and status["voice"] is False
    with pytest.raises(VoiceError, match="not installed"):
        nexus.voice.session("push")
    with pytest.raises(VoiceError, match="not installed"):
        await nexus.voice.speak("hello", "en")


MODELS = os.environ.get("NEXUS_TEST_MODELS")


@pytest.mark.skipif(not MODELS, reason="NEXUS_TEST_MODELS is not set")
@pytest.mark.parametrize(
    ("said", "language", "verb"),
    [
        ("Nexus, why is my computer slow?", "en", Verb.REPORT),
        ("Nexus, vérifie que PostgreSQL répond.", "fr", Verb.CHECK),
    ],
)
async def test_nexus_understands_its_own_voice(nexus: Nexus, said: str, language: str, verb: Verb) -> None:
    nexus.downloads.folder = Path(str(MODELS))
    with wave.open(io.BytesIO(await nexus.voice.speak(said, language))) as file:
        rate, sound = file.getframerate(), np.frombuffer(file.readframes(file.getnframes()), np.int16)
    slower = np.interp(np.arange(0, len(sound), rate / 16_000), np.arange(len(sound)), sound).astype(np.int16)
    session = nexus.voice.session("wake")
    _, finished = session.feed(np.concatenate([np.zeros(8000, np.int16), slower, np.zeros(24_000, np.int16)]).tobytes())
    heard, woke = await session.understand(finished[0])
    assert woke and heard is not None
    assert heard.language == language
    # One letter may be heard wrong. What counts is that the order is still the right one.
    assert [goal.verb for goal in Grammar(nexus.operator.catalogue()).read(heard.text).goals] == [verb]


def test_every_voice_has_its_own_name() -> None:
    assert len({person.id for person in PEOPLE}) == len(PEOPLE) == 10


def test_a_build_without_the_wake_detector_still_starts(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Claps, the shortcut and the button must still wake NEXUS when the phrase model is not there."""
    from nexus.voice import engine as module

    monkeypatch.setattr(module, "MODELS", tmp_path)
    voice = module.VoiceEngine.__new__(module.VoiceEngine)
    voice._heads = None
    assert voice.wake_heads() == []
