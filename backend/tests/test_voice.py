"""Hearing and speaking. The models themselves are tested only where they are installed."""

import asyncio
import contextlib
import io
import os
import re
import threading
import time
import wave
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from nexus.application.say import PHRASES
from nexus.bootstrap import Nexus
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.types import Verb
from nexus.settings import readable
from nexus.voice import george
from nexus.voice.darija import _LOANS, in_arabic_script
from nexus.voice.engine import (
    _NUMBERS,
    PEOPLE,
    Heard,
    Session,
    VoiceError,
    after_wake_word,
    as_it_comes,
    detector,
    spoken,
    to_wav,
    trimmed,
    voiced,
)
from nexus.voice.hearing import _NOISE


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
    assert _NOISE.match(noise) or not re.search(r"\w", noise)


def test_signs_are_written_as_words_before_they_are_said() -> None:
    assert spoken("Memory is at 91%, Chrome uses 4.2 GB [1].", "en") == (
        "Memory is at 91 percent, Chrome uses 4 point 2 gigabytes ."
    )
    assert spoken("PostgreSQL répond sur le port 5432.", "fr") == "Postgres répond sur le port 54 32."
    assert spoken("Port 3000 is free. See https://example.com/a?b=1", "en") == "Port 3000 is free. See a link"


def test_sizes_are_said_as_people_say_them() -> None:
    assert spoken("It receives 84 KB/s and sends 1.5 MB/s.", "en") == (
        "It receives 84 kilobytes a second and sends 1 point 5 megabytes a second."
    )
    assert spoken("1 GB of 2 TB, in 3 Go files", "en") == "1 gigabyte of 2 terabytes, in 3 Go files"
    assert spoken("Il reçoit 84 KB/s, il reste 16 Go.", "fr") == "Il reçoit 84 kilos par seconde, il reste 16 gigas."


def test_darija_is_respelled_so_its_digits_are_not_read_as_numbers() -> None:
    assert in_arabic_script("wakha, ghadi n7el lik lmochrou3 dyalk daba.") == "واخا، غادي نحل ليك لموشروع ديالك دابا."
    # Names, French words and real numbers stay.
    assert in_arabic_script("Sentinel AI khddam f port 5432") == "Sentinel AI خدام ف port 5432"
    assert in_arabic_script("Nsifet facture l corbeille").endswith("corbeille")


def test_a_title_in_quotes_is_read_as_it_was_written() -> None:
    answer = (
        "Jak mail jdid men 3nd Sara, lyoum m3a 10:12: “Your internship, next steps”. Goul “7ell Chrome” wla “kemmel”."
    )
    assert spoken(answer, "ary") == (
        "جاك mail جديد من عند Sara، ليوم معا 10:12: Your internship, next steps. ݣول حل Chrome ولا كمل."
    )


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
    before = finished[0][: int(16_000 * 0.3)]
    assert np.allclose(before, 100 / 32768)
    assert len(finished[0]) >= int(16_000 * 0.8)


def test_all_that_leads_up_to_a_voice_belongs_to_it() -> None:
    """Of “open Notepad” the detector is sure from the second word on. The first one is in front of it, in the sound."""
    session = Session(FakeEngine(), FakeDetector(), "talk")  # type: ignore[arg-type]
    session.feed(pcm(2.048, 20))  # the room
    session.feed(pcm(0.32, 2000))  # a soft word, which the detector does not notice
    session.feed(pcm(0.16, 20))
    session.feed(pcm(0.512, 9000))
    _, finished = session.feed(pcm(0.512, 0))
    said = np.abs(finished[0])
    assert (said > 0.05).sum() == pytest.approx(16_000 * (0.32 + 0.512), abs=700)


def test_a_sound_long_before_a_voice_is_not_part_of_it() -> None:
    session = Session(FakeEngine(), FakeDetector(), "talk")  # type: ignore[arg-type]
    session.feed(pcm(2.048, 20))
    session.feed(pcm(0.32, 2000))
    session.feed(pcm(0.64, 20))
    session.feed(pcm(0.512, 9000))
    _, finished = session.feed(pcm(0.512, 0))
    assert not ((np.abs(finished[0]) > 0.05) & (np.abs(finished[0]) < 0.1)).any()


def test_nothing_is_read_twice() -> None:
    """Two words close to one another are two sentences for the detector. The end of the first is not the start of the next."""
    session = Session(FakeEngine(), FakeDetector(), "talk")  # type: ignore[arg-type]
    session.feed(pcm(1.024, 20))
    _, first = session.feed(pcm(0.512, 9000) + pcm(0.128, 20))
    _, second = session.feed(pcm(0.512, 12000) + pcm(0.512, 20))
    assert len(first) == len(second) == 1
    loud = [round(float(np.abs(part).max()) * 32768) for part in (first[0], second[0])]
    assert loud == [9000, 12000]
    assert not np.isclose(np.abs(second[0]), 9000 / 32768).any(), "the first word is read once"


def test_a_soft_voice_is_made_louder_only_for_the_detector() -> None:
    ear = FakeDetector()
    session = Session(FakeEngine(), ear, "talk", None, 4.0)  # type: ignore[arg-type]
    session.feed(pcm(0.512, 1000))
    assert session._speech, "the detector heard it four times as loud"
    _, finished = session.feed(pcm(0.512, 0))
    assert np.abs(finished[0]).max() == pytest.approx(1000 / 32768), "and what is read is the sound as it was"


# One word each by five people, from the Speech Commands dataset by Google (CC BY 4.0): yes/9a7c1f83_nohash_5,
# stop/43fc47a7_nohash_0, go/893705bb_nohash_2, up/1acc97de_nohash_3, off/0c540988_nohash_1.
WORDS = np.load(Path(__file__).parent / "sounds" / "words.npz")


@pytest.mark.parametrize("word", WORDS.files)
def test_a_word_alone_is_noticed(word: str) -> None:
    """The detector that came with the hearing before never noticed these five, and so NEXUS did not stop at “stop”."""
    pytest.importorskip("sherpa_onnx")
    said = WORDS[word].astype(np.float32) / np.abs(WORDS[word].astype(np.float32)).max() * 0.25
    room = np.random.default_rng(1).normal(0, 0.0004, 16_000 * 4).astype(np.float32)
    room[24_000 : 24_000 + len(said)] += said
    session = Session(FakeEngine(), detector(0.5), "talk")  # type: ignore[arg-type]
    _, finished = session.feed((room * 32768).astype(np.int16).tobytes())
    assert len(finished) == 1
    assert np.abs(finished[0]).max() > 0.24, "and its loudest sound is in what is read"


def test_a_quiet_room_is_nobody() -> None:
    pytest.importorskip("sherpa_onnx")
    session = Session(FakeEngine(), detector(0.5), "talk", None, 8.0)  # type: ignore[arg-type]
    room = np.random.default_rng(2).normal(0, 10 ** (-66 / 20) * 32768, 16_000 * 20).astype(np.int16)
    assert session.feed(room.tobytes()) == (None, [])


def test_somebody_who_speaks_is_told_from_a_machine_that_is_as_loud() -> None:
    """What was heard right before a call decides whether the call was said by itself."""
    pytest.importorskip("sherpa_onnx")
    with np.load(Path(__file__).parent / "sounds" / "voices.npz") as sounds:
        speech = sounds["nexus"][:32_000].astype(np.float32) / 32768
    machine = np.random.default_rng(3).normal(0, float(np.std(speech)), 24_000).astype(np.float32)
    detects = detector(0.25)
    assert voiced(detects, speech, 0.64) == 1.0
    assert voiced(detects, machine, 0.64) == 0.0
    assert voiced(detects, np.concatenate([speech, machine]), 0.64) == 0.0, "only the last moment counts"
    assert voiced(detects, speech[:100], 0.64) == 0.0, "too short to say"


async def test_letting_go_of_the_button_ends_the_order() -> None:
    session = Session(FakeEngine("stop"), FakeDetector(), "push")  # type: ignore[arg-type]
    session.feed(pcm(0.5, 9000))
    assert len(session.flush()) == 1


async def test_a_second_detector_says_whether_somebody_is_speaking_right_now() -> None:
    """The one that ends orders waits. The impatient one tells a call that nothing follows the name."""
    session = Session(FakeEngine(), FakeDetector(), "push", FakeDetector())  # type: ignore[arg-type]
    session.feed(pcm(0.512, 9000))
    assert session.talking
    session.mark()
    session.feed(pcm(0.256, 9000))
    session.feed(pcm(0.256, 0))
    assert not session.talking
    assert session.after == pytest.approx(0.256), "a quarter of a second of voice since the mark"
    session.feed(pcm(0.512, 0))
    assert session.after == pytest.approx(0.256), "silence is not counted"
    assert len(session._pause.done) == 0, "what it heard is not kept twice"


async def test_what_a_room_answers_after_the_last_word_is_nobody_who_speaks() -> None:
    class Slow(FakeDetector):
        """Takes everything for speech, as the real one does with the end of a word in a large room."""

        def is_speech_detected(self) -> bool:
            return True

    session = Session(FakeEngine(), FakeDetector(), "push", Slow())  # type: ignore[arg-type]
    session.feed(pcm(0.8, 9000))
    session.mark()
    assert not session.rings
    session.feed(pcm(0.16, 400))
    assert not session.rings, "a word may have a silence of this length in it"
    session.feed(pcm(0.16, 400))
    assert session.rings
    counted = session.after
    session.feed(pcm(0.48, 400))
    assert session.talking and session.after == counted, "it is not counted, though the detector says that it is speech"
    session.feed(pcm(0.16, 2000))
    assert not session.rings, "somebody at the other end of the room"


def voice(before: float, speaking: float, after: float, rate: int = 44_100) -> np.ndarray:
    tone = 0.3 * np.sin(2 * np.pi * 220 * np.arange(int(speaking * rate)) / rate)
    return np.concatenate([np.zeros(int(before * rate)), tone, np.zeros(int(after * rate))]).astype(np.float32)


def test_the_silence_the_voice_puts_around_a_sentence_is_cut() -> None:
    """Supertonic begins and ends everything with about half a second of nothing. Every answer began that much late."""
    rate = 44_100
    sentence = trimmed(voice(0.5, 0.4, 0.6), rate, "Chrome is open.")
    assert len(sentence) / rate == pytest.approx(0.03 + 0.4 + 0.25, abs=0.011)
    assert np.abs(sentence[: int(0.02 * rate)]).max() == 0, "a moment of silence stays before the first sound"
    assert np.abs(sentence[int(0.04 * rate) : int(0.4 * rate)]).max() > 0.29, "and nothing of the voice is lost"
    clause = trimmed(voice(0.5, 0.4, 0.6), rate, "Memory is at 20%,")
    assert len(clause) / rate == pytest.approx(0.03 + 0.4 + 0.1, abs=0.011), "a comma is a shorter pause"


def test_a_voice_that_ends_at_once_is_given_its_pause() -> None:
    rate = 44_100
    assert len(trimmed(voice(0.0, 0.4, 0.0), rate, "Yes?")) / rate == pytest.approx(0.4 + 0.25, abs=0.011)


def test_silence_and_nothing_are_left_as_they_are() -> None:
    assert len(trimmed(np.zeros(4410, np.float32), 44_100)) == 4410
    assert len(trimmed(np.zeros(0, np.float32), 44_100)) == 0


class FakeVoice:
    """Stands where Supertonic stands: counts what it is asked to say."""

    def __init__(self) -> None:
        self.made: list[str] = []

    def generate(self, text: str, config: object) -> SimpleNamespace:
        self.made.append(text)
        return SimpleNamespace(samples=[0.0] * 100 + [0.5, -0.5] * 2000 + [0.0] * 100, sample_rate=44_100)


@pytest.fixture
def speaking(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> FakeVoice:
    pytest.importorskip("sherpa_onnx")
    made = FakeVoice()
    nexus.voice._voice = made
    monkeypatch.setattr(nexus.voice, "_load_voice", lambda: made)
    return made


async def test_a_short_sentence_is_made_once_and_then_kept_as_sound(nexus: Nexus, speaking: FakeVoice) -> None:
    assert not nexus.voice.ready("Yes?", "en")
    first = await nexus.voice.sound("Yes?", "en")
    assert nexus.voice.ready("Yes?", "en")
    again = await nexus.voice.sound("Yes?", "en")
    assert speaking.made == ["Yes?"]
    assert again[0] is first[0]
    assert not first[0].flags.writeable, "it is played more than once, so nobody may change it"
    # Giving the memory of the large models back does not lose it: it is what answers the next call.
    nexus.voice.release()
    assert nexus.voice.ready("Yes?", "en")


async def test_another_voice_or_speed_or_language_is_another_sound(nexus: Nexus, speaking: FakeVoice) -> None:
    await nexus.voice.prepare("Yes?", "en")
    nexus.settings.update({"voice": {"speaker": "vega"}})
    assert not nexus.voice.ready("Yes?", "en")
    await nexus.voice.prepare("Yes?", "en")
    nexus.settings.update({"voice": {"speed": 1.2}})
    assert not nexus.voice.ready("Yes?", "en")
    assert not nexus.voice.ready("Yes?", "fr")
    assert len(speaking.made) == 2


async def test_a_long_answer_is_not_kept_and_the_kept_ones_are_few(nexus: Nexus, speaking: FakeVoice) -> None:
    long = "The processor is at 12 percent, the memory at 61 percent and the disk at 70 percent."
    await nexus.voice.sound(long, "en")
    assert not nexus.voice.ready(long, "en")
    for number in range(30):
        await nexus.voice.sound(f"Sentence {number}.", "en")
    assert len(nexus.voice._sounds) == 24
    assert not nexus.voice.ready("Sentence 0.", "en"), "the one that was not said for the longest time left"
    assert nexus.voice.ready("Sentence 29.", "en")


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
    assert {person.id for person in PEOPLE} == {"george", *_NUMBERS}, "each of the others stands in the table of theirs"


class FakeGeorge:
    pack, loaded = "voice-george", False

    def __init__(self) -> None:
        self.ready, self.said = True, list[str]()

    def load(self) -> None:
        self.loaded = True

    def close(self) -> None:
        self.loaded = False

    def begin(self, text: str, speed: float) -> Iterator[np.ndarray]:
        self.said.append(text)
        yield np.full(2400, 0.2, np.float32)


async def test_george_speaks_english_and_the_other_languages_stay_as_they_were(
    nexus: Nexus, speaking: FakeVoice, monkeypatch: pytest.MonkeyPatch
) -> None:
    george = FakeGeorge()
    monkeypatch.setattr(nexus.voice, "_george", george)
    voice = nexus.voice
    assert nexus.settings.current.voice.speaker == "george"
    assert [voice.who(language) for language in ("en", "fr", "ary")] == ["george", "atlas", "atlas"]
    _, rate = await voice.sound("Memory is at 91%.", "en")
    await voice.sound("La mémoire est à 91 %.", "fr")
    assert (george.said, rate) == (["Memory is at 91 percent."], 24_000)
    assert speaking.made == ["La mémoire est à 91 pour cent."]

    # Until his part is on this computer, the voice there was says everything, and what it said is not taken for his.
    george.ready = False
    assert voice.who("en") == "atlas" and not voice.ready("Memory is at 91%.", "en")
    nexus.settings.update({"voice": {"speaker": "vega"}})
    george.ready = True
    assert voice.who("en") == "vega"


def test_the_voice_that_will_speak_next_is_read_first(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    george, read = FakeGeorge(), list[str]()
    monkeypatch.setattr(nexus.voice, "_george", george)
    monkeypatch.setattr(nexus.voice, "_load_ears", lambda: None)
    monkeypatch.setattr(nexus.voice._ending, "load", lambda: None)
    monkeypatch.setattr(nexus.voice, "_load_voice", lambda: read.append("supertonic"))
    monkeypatch.setattr(nexus.downloads, "ready", lambda pack: True)
    nexus.voice.warm()
    assert george.loaded and nexus.voice.loaded and read == []
    nexus.voice.release()
    assert not george.loaded
    nexus.settings.update({"voice": {"hears": "darija"}})  # and the answers are in Darija
    nexus.voice.warm()
    assert not george.loaded and read == ["supertonic"]


def test_george_takes_the_place_of_a_voice_that_nobody_chose() -> None:
    assert readable({"written": 8, "voice": {"speaker": "atlas"}}).voice.speaker == "george"
    assert readable({"written": 8, "voice": {"speaker": "nova"}}).voice.speaker == "nova"
    assert readable({"written": 9, "voice": {"speaker": "atlas"}}).voice.speaker == "atlas", "that one was chosen"


def test_there_are_five_voices_and_whoever_had_another_keeps_one_like_it() -> None:
    assert [(person.name, person.kind) for person in PEOPLE] == [
        ("George", "man"), ("Atlas", "man"), ("Castor", "man"), ("Vega", "woman"), ("Nova", "woman"),
    ]  # fmt: skip
    kinds = {person.id: person.kind for person in PEOPLE}
    gone = {"mira": "woman", "lyra": "woman", "electra": "woman", "orion": "man", "altair": "man", "rigel": "man"}
    for name, kind in gone.items():
        kept = readable({"written": 9, "voice": {"speaker": name, "speed": 1.2}}).voice
        assert (kinds[kept.speaker], kept.speed) == (kind, 1.2)


def test_a_thousand_with_its_comma_is_no_fraction() -> None:
    assert spoken("1,250 files and 3,5", "en") == "1250 files and 3 point 5"
    assert spoken("3,5 Go", "fr") == "3 virgule 5 gigas"


@pytest.mark.skipif(not MODELS, reason="NEXUS_TEST_MODELS is not set")
async def test_what_george_says_is_understood(nexus: Nexus) -> None:
    nexus.downloads.folder = Path(str(MODELS))
    assert nexus.voice.who("en") == "george"
    for said in (
        "Your project is open in VS Code.",
        "GitHub says that all checks passed.",
        "Everything is up to date.",
    ):
        sound, rate = await nexus.voice.sound(said, "en")
        slower = np.interp(np.arange(0, len(sound), rate / 16_000), np.arange(len(sound)), sound).astype(np.float32)
        assert (await nexus.voice.transcribe(slower)).text == said


def test_a_build_without_the_wake_detector_still_starts(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Claps, the shortcut and the button must still wake NEXUS when the phrase model is not there."""
    from nexus.voice import engine as module
    from nexus.voice import wake

    monkeypatch.setattr(wake, "MODELS", tmp_path)
    voice = module.VoiceEngine.__new__(module.VoiceEngine)
    voice._heads = None
    assert voice.wake_heads() == []


# -- a sentence that is heard while it is made ----------------------------------------------------------


@pytest.mark.parametrize("cuts", [(), (0.2,), (0.52, 0.9), (0.3, 0.6, 0.95, 1.1, 1.3), (0.9, 1.0, 1.05)])
def test_a_sentence_in_parts_is_the_same_as_the_whole_one(cuts: tuple[float, ...]) -> None:
    """A tone, a pause in the middle that is longer than the one at the end, and a tone."""
    rate = 24_000
    whole = np.concatenate([voice(0.3, 0.3, 0.4, rate), voice(0.0, 0.2, 0.5, rate)])
    parts = np.split(whole, [int(cut * rate) for cut in cuts])
    given = [*as_it_comes(parts, rate, "Chrome is open.")]
    assert np.array_equal(np.concatenate(given), trimmed(whole, rate, "Chrome is open."))
    assert all(len(part) % 3 == 0 for part in given), "each begins on a sample at 16 kHz"


async def test_the_first_part_is_there_before_the_last_one_is_made(
    nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    goes_on, tone = threading.Event(), voice(0.0, 0.5, 0.0, 24_000)
    monkeypatch.setattr(nexus.voice, "who", lambda language: "george")

    def begin(text: str, speed: float) -> Iterator[np.ndarray]:
        yield tone
        assert goes_on.wait(5)
        yield tone

    monkeypatch.setattr(nexus.voice._george, "begin", begin)
    parts = nexus.voice.say("Good evening, sir.", "en")
    first, rate = await anext(parts)
    assert (len(first), rate) == (12_000, 24_000)
    goes_on.set()
    rest = [part async for part, _ in parts]
    assert sum(map(len, rest)) == 12_000 + 6_000, "and the pause behind it"
    assert nexus.voice.ready("Good evening, sir.", "en"), "a short one is kept whole"
    assert len((await nexus.voice.sound("Good evening, sir.", "en"))[0]) == 30_000


async def test_what_goes_wrong_in_the_middle_is_told(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nexus.voice, "who", lambda language: "george")

    def begin(text: str, speed: float) -> Iterator[np.ndarray]:
        yield voice(0.0, 0.5, 0.0, 24_000)
        raise VoiceError("The voice stopped.")

    monkeypatch.setattr(nexus.voice._george, "begin", begin)
    parts = nexus.voice.say("Good evening, sir.", "en")
    await anext(parts)
    with pytest.raises(VoiceError, match="The voice stopped"):
        await anext(parts)
    assert not nexus.voice.ready("Good evening, sir.", "en")


async def test_nobody_goes_on_making_what_is_not_wanted_any_more(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nexus.voice, "who", lambda language: "george")
    made: list[int] = []

    def begin(text: str, speed: float) -> Iterator[np.ndarray]:
        for number in range(100):
            made.append(number)
            time.sleep(0.01)
            yield voice(0.0, 0.5, 0.0, 24_000)

    monkeypatch.setattr(nexus.voice._george, "begin", begin)
    async with contextlib.aclosing(nexus.voice.say("A long story.", "en")) as parts:
        await anext(parts)
    await asyncio.sleep(0.1)
    assert len(made) < 10 and nexus.voice._speaking.acquire(timeout=1)
    nexus.voice._speaking.release()


@pytest.mark.parametrize(
    ("pace", "ahead", "left", "begins"),
    [
        (0.25, 0.55, 5.0, True),  # a laptop: the next half a second takes 0.15 s
        (0.8, 0.55, 5.0, False),  # slow: it waits for one part more
        # It is taken for half as slow again as it was measured, because it does not stay as fast as it was.
        (0.8, 1.05, 4.5, False),
        (0.8, 3.0, 4.5, True),
        (1.5, 1.05, 4.5, False),  # slower than the voice: most of it has to be there first
        (1.5, 4.3, 1.0, True),
        (3.0, 0.1, 0.0, True),  # there is nothing more to make
    ],
)
def test_the_first_part_is_only_given_when_the_next_will_be_there_in_time(
    pace: float, ahead: float, left: float, begins: bool
) -> None:
    assert george._may_begin(ahead, left, pace) is begins


def test_a_network_is_cut_and_its_pieces_say_what_they_need() -> None:
    """In → double → (cut) → plus one → out, written by hand the way the format says."""
    from nexus.voice.cutting import Network, _field, _value

    def node(takes: str, gives: str, kind: str) -> bytes:
        return _field(1, _field(1, takes.encode()) + _field(2, gives.encode()) + _field(4, kind.encode()))

    graph = (
        node("in", "middle", "A")
        + node("middle", "sum", "B")
        + node("sum", "out", "C")
        + _field(2, b"whole")
        + _field(5, _field(8, b"weight"))
        + _field(11, _value("in"))
        + _field(12, _value("out"))
    )
    whole = Network(b"\x08\x08" + _field(7, graph))
    assert whole.values == ["middle", "sum", "out"]
    first, second = whole.between([], ["middle"]), whole.between(["middle"], ["out"])
    assert first.startswith(b"\x08\x08") and b"sum" not in first and b"in" in first
    assert Network(second).values == ["sum", "out"] and set(Network(second)._given) == {"middle"}
    assert b"weight" not in second, "nobody needs it"
    either = Network(whole.between([], ["out"], either=["sum"]))
    assert either.values == ["middle", "sum/own", "sum", "out"], (
        "it makes the value, and takes another where one is told"
    )
    assert set(either._given) == {"in", "sum/told", "told"}
