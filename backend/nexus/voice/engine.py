"""Speech in and out: Silero finds the voice, one of two hearings reads it, and Supertonic answers, or George.

The two large models stay in memory only while a conversation goes on.

Sound is handled in memory and dropped. Nothing is written to disk and nothing leaves the computer.
"""

import asyncio
import contextlib
import gc
import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncGenerator, Callable, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal, NamedTuple

import numpy as np
from rapidfuzz import fuzz

from nexus.domain.language.arabic import is_arabic
from nexus.domain.language.grammar import language_of
from nexus.domain.language.lexicon import WAKE_WORDS
from nexus.domain.language.text import fold
from nexus.domain.language.types import Language
from nexus.infrastructure import hardware
from nexus.infrastructure.downloads import PACKS, Downloads
from nexus.settings import SettingsStore, Speaker
from nexus.voice import george
from nexus.voice.commands import command_of
from nexus.voice.darija import without_quotes
from nexus.voice.ending import Ending, mended
from nexus.voice.george import George
from nexus.voice.hearing import RATE, Fihria, Hearing, Parakeet, VoiceError, to_wav
from nexus.voice.owner import Owner
from nexus.voice.wake import MODELS, Head, heads

log = logging.getLogger(__name__)

__all__ = ["RATE", "Heard", "Session", "VoiceEngine", "VoiceError", "addressed", "after_wake_word", "is_call", "to_wav"]
_WINDOW = 512
_FOLLOW_UP_SECONDS = 8.0
# From how sure on, and for how long, it is somebody who speaks. With 0.2 s one “stop” in five was never noticed.
SPEECH, _SOMEBODY, _A_WORD = MODELS / "speech.onnx", 0.35, 0.1
# What is kept around the voice that the detector noticed: at least so much before and after it, and all that led up to it.
_BEFORE, _AFTER, _KEPT = RATE * 3 // 10, RATE // 5, RATE * 24
# How that is found: in steps of 20 ms, what is so many decibels above the room, without a gap longer than 0.2 s, and at
# most a second back. The room is what the two seconds before were like.
_STEP, _ABOVE, _GAP, _BACK, _ROOM = RATE // 50, 9.0, 10, 50, 100
# More steps sound cleaner and take longer. Five answers in about a sixth of the time it takes to say.
_STEPS = 5
# A pause this short does not end an order. It is long enough to see that nothing follows a name.
_PAUSE = 0.25
# The silence after which what was said so far is read. In a conversation that ends nothing yet: whether the sentence
# is over is told by `ending`. A window with a button has nobody who tells it, so there the silence is a longer one.
_STILL = {"talk": 0.5, "push": 1.2, "wake": 0.8}
# A sentence this short that nothing is known by is read a second time, by somebody who expects an order. Not a question: a
# model answers it, whatever it is about.
_A_FEW_WORDS = 3.0
_ASKS = re.compile(
    r"(?i)^\W*(?:what|how|why|who|when|where|which|is|are|do|does|did|was|were|tell|explain|comment|pourquoi|quand|qui|que"
    r"|quoi|quel|quelle|est|c'est|combien)\b"
)
# What it hopes for then, before any name: what ends a talk is said softly, at its end, and is wanted most.
_ENDS_A_TALK = ("Go to sleep", "Stop")
# It expects its own name so much that it hears “next song” as one.
_ONLY_NEXUS = re.compile(r"(?i)^\W*nexus\W*$")
# A room answers for a moment after the last word, and the detector of speech takes that for speech. It is over when the
# last quarter of a second is this much softer than the loudest moment of the words before it.
_WORDS, _SOFTER = 2.0, 1 / 16
Mode = Literal["talk", "push", "wake"]
# Short sentences are said again and again: “Yes?”, “One moment.”, “Done.” Once made, they are kept as sound.
_SHORT, _SOUNDS = 64, 24
_AT_ONCE = 8 << 20
# The voice puts about half a second of silence before and after everything it says. What is kept of it, in
# seconds: a moment before the first sound, the pause after a sentence, and the shorter one after a comma.
_LEAD, _PAUSE_AFTER, _BREATH = 0.03, 0.25, 0.1


@dataclass(frozen=True, slots=True)
class Person:
    """One of the voices. `pitch` was measured on the same sentences, in hertz. `pack` is the part that he comes with."""

    id: Speaker
    name: str
    kind: Literal["woman", "man"]
    pitch: int
    pack: str = "voice"
    # Where he comes from, when that is what one hears first.
    accent: str = ""


# Few enough to try them all: George, a deep man and a lively one, a calm woman and a bright one.
PEOPLE: tuple[Person, ...] = (
    Person("george", "George", "man", 143, George.pack, "British"),
    Person("atlas", "Atlas", "man", 89),
    Person("castor", "Castor", "man", 149),
    Person("vega", "Vega", "woman", 190),
    Person("nova", "Nova", "woman", 176),
)
# Where each of them stands in the table of Supertonic, which holds ten.
_NUMBERS: dict[Speaker, int] = {"vega": 0, "nova": 1, "castor": 5, "atlas": 6}
# Who says what George does not: French, Darija, and everything until his part is here.
_OTHERWISE: Speaker = "atlas"


@dataclass(frozen=True, slots=True)
class Heard:
    text: str
    language: str
    seconds: float
    written: str = ""
    """What was written down, before a name or a short order in it was put right."""


def detector(still: float) -> Any:
    """Says where somebody speaks in a sound. `still` is the silence after which what they said is given back.

    The network is Silero VAD 6.3 (MIT, see `models/speech.LICENSE`). It is part of the program: with version 4, which came
    with the hearing, a soft “stop” or “yes” was often not noticed at all."""
    import sherpa_onnx

    if not SPEECH.is_file():
        raise VoiceError("The part that notices a voice is missing from this build.")
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(SPEECH)
    config.silero_vad.threshold = _SOMEBODY
    config.silero_vad.min_silence_duration = still
    config.silero_vad.min_speech_duration = _A_WORD
    config.silero_vad.max_speech_duration = 20.0
    config.sample_rate = RATE
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=40)


def voiced(detects: Any, sound: np.ndarray, seconds: float) -> float:
    """In how much of the last `seconds` of a sound somebody speaks, from 0 to 1."""
    detects.reset()
    told = []
    for at in range(0, len(sound) - _WINDOW + 1, _WINDOW):
        detects.accept_waveform(sound[at : at + _WINDOW])
        told.append(bool(detects.is_speech_detected()))
    last = told[-round(seconds * RATE / _WINDOW) :]
    return sum(last) / len(last) if last else 0.0


class VoiceEngine:
    """Loads each model on first use and keeps it. One lock per model: they are not reentrant."""

    def __init__(self, downloads: Downloads, settings: SettingsStore) -> None:
        self._downloads, self._settings = downloads, settings
        # What the user speaks decides which of the two reads it.
        self._hearings: dict[str, Hearing] = {"european": Parakeet(downloads), "darija": Fihria(downloads)}
        self._voice: Any = None
        self._george = George(downloads)
        self._ending = Ending()
        # The voice it belongs to, if it was asked to learn it.
        self.owner = Owner(downloads)
        self._heads: list[Head] | None = None
        self._notices: Any = None
        # Whether a sentence is an order NEXUS can read. It settles whether a doubtful name was meant.
        self.reads: Callable[[str], bool] = lambda text: True
        # Whether it is one that does not say yet what it is about.
        self.begun: Callable[[str], bool] = lambda text: False
        # The names of the programs, the sites and the projects here, and a sentence with the one in it that was said.
        self.names: Callable[[], Sequence[str]] = tuple
        self.meant: Callable[[str], str] = lambda text: text
        self._hearing, self._speaking = threading.Lock(), threading.Lock()
        self._sounds: OrderedDict[tuple[str, str, str, float], tuple[np.ndarray, int]] = OrderedDict()
        self._kept = threading.Lock()
        # How long it takes here to make a second of sound, in seconds, by the sentences that were said so far.
        self.pace: float | None = None

    def status(self) -> dict[str, Any]:
        try:
            import sherpa_onnx  # noqa: F401
        except ImportError:
            return {"available": False, "ears": False, "voice": False, "people": []}
        return {
            "available": True,
            "ears": self._downloads.ready(self.hearing.pack),
            "voice": self._downloads.ready("voice"),
            "people": [asdict(person) for person in PEOPLE],
        }

    def wake_heads(self) -> list[Head]:
        """What may wake NEXUS. The phrases it knows are part of the program, nothing is downloaded."""
        if self._heads is None:
            # A build without the detectors still wakes with claps, the shortcut and the button.
            self._heads = heads()
            if not self._heads:
                log.warning("The wake phrase detector is not part of this build")
        return self._heads

    def voiced(self, sound: np.ndarray, seconds: float) -> float:
        """In how much of the last `seconds` of a sound somebody speaks, from 0 to 1."""
        self._notices = self._notices or detector(_PAUSE)
        return voiced(self._notices, sound, seconds)

    @property
    def hearing(self) -> Hearing:
        return self._hearings[self._settings.current.voice.hears]

    def warm(self) -> None:
        """Reads both large models, the hearing first: it is needed first."""
        with self._hearing:
            self._load_ears()
        self._ending.load()
        with self._speaking:
            if self.who(self._answers_in) == "george":
                self._george.load()
            elif self._downloads.ready("voice"):
                self._load_voice()

    def fetch(self) -> None:
        """Reads the files of the large models once, and keeps nothing of them. The system does, as long as it has room,
        and the first call of the day does not wait for the disk."""
        packs = [pack for pack in (self.hearing.pack, "voice", George.pack) if self._downloads.ready(pack)]
        for part in {part for pack in packs for part in PACKS[pack].parts}:
            where = self._downloads.path(part)
            for file in sorted(where.rglob("*")) if where.is_dir() else [where]:
                if file.is_file():
                    with contextlib.suppress(OSError), file.open("rb") as read:
                        while read.read(_AT_ONCE):
                            pass

    def release(self) -> None:
        """Gives the memory of the large models back. They are read again when they are needed.

        The short sentences that were already made stay: they are what answers a call before anything is read.
        """
        with self._hearing:
            for hearing in self._hearings.values():
                hearing.close()
        self._ending.close()
        self.owner.release()
        with self._speaking:
            self._voice = None
            self._george.close()
        gc.collect()

    @property
    def loaded(self) -> bool:
        speaks = self._voice is not None or self._george.loaded
        return speaks or any(hearing.loaded for hearing in self._hearings.values())

    # -- hearing ------------------------------------------------------------------------------

    def _load_ears(self) -> Hearing:
        """The hearing that is chosen now, in memory, and the other one out of it."""
        chosen = self.hearing
        if not self._downloads.ready(chosen.pack):
            raise VoiceError("Hearing is not installed. Get it in Settings, under Voice.")
        for hearing in self._hearings.values():
            if hearing is not chosen:
                hearing.close()
        chosen.load()
        return chosen

    def _transcribe(self, samples: np.ndarray, name: str) -> Heard:
        with self._hearing:
            ears = self._load_ears()
            text = ears.read(samples, name)
            if len(samples) <= _A_FEW_WORDS * RATE and not self._known(text) and not _ASKS.match(text):
                hoped = () if _ONLY_NEXUS.match(text) else (*_ENDS_A_TALK, *self.names())
                again = ears.again(samples, hoped)
                text = again if again and self._known(again) else text
        written = text
        text = self.meant(mended(text, self.begun)) if re.search(r"\w", text) else ""
        # One word in Arabic letters is enough: nobody mixes them into a sentence that is French or English.
        language = Language.DARIJA if is_arabic(text) else language_of(text)
        return Heard(text, language.value, round(len(samples) / RATE, 2), written)

    def _known(self, text: str) -> bool:
        """Whether this is a word for NEXUS itself, or an order that it can read."""
        order = named.order if (named := addressed(text)).name == "yes" else text
        return command_of(order) is not None or self.reads(order)

    async def transcribe(self, samples: np.ndarray, name: str = "") -> Heard:
        """What was said. `name` is what NEXUS was just called, when the call is part of the sound."""
        return await asyncio.to_thread(self._transcribe, samples, name)

    async def ending(self, samples: np.ndarray) -> float | None:
        """How likely it is that whoever said this has finished, by the sound of it. From 0 to 1."""
        return await asyncio.to_thread(self._ending.chance, samples)

    def session(self, mode: Mode, louder: float = 1.0) -> "Session":
        """An open ear. `louder` is for a microphone that hears its user softly: the detector of speech needs more."""
        if not self._downloads.ready(self.hearing.pack):
            raise VoiceError("Hearing is not installed. Get it in Settings, under Voice.")
        return Session(self, detector(_STILL[mode]), mode, detector(_PAUSE), louder)

    # -- speaking -----------------------------------------------------------------------------

    def who(self, language: str) -> Speaker:
        """Who says something in this language: the voice that was chosen, unless that is George and he cannot."""
        chosen = self._settings.current.voice.speaker
        return chosen if chosen != "george" or (language == "en" and self._george.ready) else _OTHERWISE

    @property
    def _answers_in(self) -> str:
        """The language that the next answer will most likely be in."""
        chosen = self._settings.current
        said = "ary" if chosen.voice.hears == "darija" else "en"
        return said if chosen.interface.reply_in == "auto" else chosen.interface.reply_in

    def _load_voice(self) -> Any:
        if self._voice is None:
            if not self._downloads.ready("voice"):
                raise VoiceError("Speech is not installed. Get it in Settings, under Voice.")
            import sherpa_onnx

            folder = self._downloads.path("supertonic")
            self._voice = sherpa_onnx.OfflineTts(
                sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(
                            duration_predictor=str(folder / "duration_predictor.int8.onnx"),
                            text_encoder=str(folder / "text_encoder.int8.onnx"),
                            vector_estimator=str(folder / "vector_estimator.int8.onnx"),
                            vocoder=str(folder / "vocoder.int8.onnx"),
                            tts_json=str(folder / "tts.json"),
                            unicode_indexer=str(folder / "unicode_indexer.bin"),
                            voice_style=str(folder / "voice.bin"),
                        ),
                        num_threads=hardware.hands(),
                    )
                )
            )
        return self._voice

    def _made(self, text: str, language: str) -> Iterator[tuple[np.ndarray, int]]:
        """A sentence from its beginning to its end, each part as soon as it can be heard without a gap before the next.
        One of the voices makes it in parts. The other makes all of it at once."""
        speaker, speed = self.who(language), self._settings.current.voice.speed
        key = (text, language, speaker, speed)
        with self._kept:
            kept = self._sounds.get(key)
            if kept:
                self._sounds.move_to_end(key)
        if kept:
            yield kept
            return
        parts: list[np.ndarray] = []
        with self._speaking:
            if speaker == "george":
                made, rate = self._george.begin(spoken(text, language), speed), george.RATE
            else:
                self._load_voice()
                began = time.monotonic()
                whole, rate = self._by_supertonic(spoken(text, language), language, speaker, speed)
                took, sound = time.monotonic() - began, trimmed(whole, rate, text)
                pace = took * rate / max(1, len(sound))
                self.pace = pace if self.pace is None else 0.6 * self.pace + 0.4 * pace
                made = iter([sound])
            for part in as_it_comes(made, rate, text) if speaker == "george" else made:
                parts.append(part)
                yield part, rate
        if not sum(map(len, parts)):
            raise VoiceError("There is nothing to say.")
        if len(text) <= _SHORT:
            sound = np.concatenate(parts)
            sound.setflags(write=False)  # it is played more than once
            with self._kept:
                self._sounds[key] = sound, rate
                while len(self._sounds) > _SOUNDS:
                    self._sounds.popitem(last=False)

    def _say(self, text: str, language: str) -> tuple[np.ndarray, int]:
        parts = [*self._made(text, language)]
        with self._kept:
            kept = self._sounds.get((text, language, self.who(language), self._settings.current.voice.speed))
        return kept or (np.concatenate([part for part, _ in parts]), parts[0][1])

    async def say(self, text: str, language: str) -> AsyncGenerator[tuple[np.ndarray, int]]:
        """The samples of a sentence and their rate, as they come. Whoever stops asking ends the work on it."""
        loop, parts = asyncio.get_running_loop(), asyncio.Queue[tuple[np.ndarray, int] | None]()
        left = threading.Event()

        def make() -> None:
            with contextlib.closing(self._made(text[:1200], language)) as made:  # type: ignore[type-var]
                for part in made:
                    if left.is_set():
                        return
                    loop.call_soon_threadsafe(parts.put_nowait, part)

        making = asyncio.ensure_future(asyncio.to_thread(make))
        making.add_done_callback(lambda _: parts.put_nowait(None))
        try:
            while (part := await parts.get()) is not None:
                yield part
            await making  # what went wrong is told here
        finally:
            left.set()

    def room(self, language: str) -> int:
        """In how many letters the first piece of an answer should end, so that nobody waits long for its sound."""
        if self.who(language) == "george":
            # He begins before the sentence is finished. One that is whole sounds better than three pieces of it.
            return 120 if self._george.pace is not None and self._george.pace < 0.5 else 80
        return letters_at(self.pace)

    def _by_supertonic(self, text: str, language: str, speaker: Speaker, speed: float) -> tuple[np.ndarray, int]:
        import sherpa_onnx

        config = sherpa_onnx.GenerationConfig()
        config.sid = _NUMBERS[speaker]
        config.speed, config.num_steps = speed, _STEPS
        config.extra = {"lang": "ar" if language == "ary" else language}
        audio = self._load_voice().generate(text, config)
        return np.asarray(audio.samples, dtype=np.float32), int(audio.sample_rate)

    async def sound(self, text: str, language: str) -> tuple[np.ndarray, int]:
        """The samples of a sentence and their rate."""
        return await asyncio.to_thread(self._say, text[:1200], language)

    async def prepare(self, text: str, language: str) -> None:
        """Makes a short sentence before it is needed, so that saying it later takes no time."""
        await self.sound(text, language)

    def ready(self, text: str, language: str) -> bool:
        """Whether this sentence can be said at once, in the voice and at the speed that are chosen now."""
        with self._kept:
            return (text[:1200], language, self.who(language), self._settings.current.voice.speed) in self._sounds

    async def speak(self, text: str, language: str) -> bytes:
        return to_wav(*await self.sound(text, language))


class Session:
    """One open microphone. Feed it sound, read what it understood."""

    def __init__(self, engine: VoiceEngine, detector: Any, mode: Mode, pause: Any = None, louder: float = 1.0) -> None:
        self._engine, self._detector, self.mode, self._louder = engine, detector, mode, louder
        # A second, impatient detector. It ends nothing: it says whether somebody is speaking right now.
        self._pause = pause
        self.talking = False
        # Seconds since the last word.
        self.quiet = 0.0
        # Seconds in which somebody spoke since `mark`.
        self.after = 0.0
        # Nobody speaks any more, whatever the detector says: only the room still sounds.
        self.rings = False
        self._left = np.zeros(0, dtype=np.float32)
        # The last seconds, so an utterance can be taken from just before the detector noticed it.
        self._recent = np.zeros(0, dtype=np.float32)
        self._heard = 0
        # Up to where the sound has been given away. What was read once is not read again.
        self._given = 0
        self._speech = False
        self._awake_for = 0.0

    def feed(self, block: bytes) -> tuple[bool | None, list[np.ndarray]]:
        """Returns whether speech began or ended, and the finished utterances."""
        sound = np.frombuffer(block[: len(block) - len(block) % 2], dtype=np.int16)
        samples: np.ndarray = sound.astype(np.float32) / np.float32(32768)
        self._awake_for = max(0.0, self._awake_for - len(samples) / RATE)
        samples = np.concatenate([self._left, samples])
        whole = len(samples) - len(samples) % _WINDOW
        self._recent = np.concatenate([self._recent, samples[:whole]])[-_KEPT:]
        self.rings = self._fades()
        for start in range(0, whole, _WINDOW):
            window = np.clip(samples[start : start + _WINDOW] * self._louder, -1, 1)
            self._detector.accept_waveform(window)
            if self._pause is not None:
                self._pause.accept_waveform(window)
        if self._pause is not None:
            while not self._pause.empty():
                self._pause.pop()
            talked, self.talking = self.talking, bool(self._pause.is_speech_detected())
            self.after += whole / RATE if self.talking and not self.rings else 0.0
            self.quiet = 0.0 if self.talking else max(self.quiet, _PAUSE if talked else 0.0) + whole / RATE
        self._left = samples[whole:]
        self._heard += whole
        speech = bool(self._detector.is_speech_detected())
        change = speech if speech != self._speech else None
        self._speech = speech
        return change, list(self._finished())

    def _fades(self) -> bool:
        words = self._recent[-int(_WORDS * RATE) :]
        loud: np.ndarray = np.sqrt((words[len(words) % _WINDOW :].reshape(-1, _WINDOW) ** 2).mean(axis=1))
        return len(loud) > 0 and bool(loud[-round(_PAUSE * RATE / _WINDOW) :].max() < loud.max() * _SOFTER)

    def mark(self) -> None:
        """From here on, `after` counts the seconds in which somebody speaks."""
        self.after = 0.0

    def lately(self, seconds: float) -> np.ndarray:
        """The last seconds as they were heard, whether they were taken for speech or not."""
        return self._recent[-max(1, int(seconds * RATE)) :].copy()

    def flush(self) -> list[np.ndarray]:
        """The user let go of the button: what was said so far is the whole order."""
        self._detector.flush()
        return list(self._finished())

    def _finished(self) -> Iterator[np.ndarray]:
        while not self._detector.empty():
            segment = self._detector.front
            oldest = self._heard - len(self._recent)
            start = max(0, segment.start - oldest)
            begin = max(0, self._given - oldest, min(start, _onset(self._recent, start)) - _BEFORE)
            end = start + len(segment.samples) + _AFTER
            self._given = min(end, len(self._recent)) + oldest
            yield self._recent[begin:end].copy()
            self._detector.pop()

    async def understand(self, samples: np.ndarray) -> tuple[Heard | None, bool]:
        """The order, and whether the wake word was just said. In wake mode the rest is dropped."""
        heard = await self._engine.transcribe(samples)
        order, call = after_wake_word(heard.text)
        if call == "yes" and not order:
            self._awake_for = _FOLLOW_UP_SECONDS
            return None, True
        if call == "yes" or (call == "maybe" and self._engine.reads(order)):
            self._awake_for = 0.0
            return replace(heard, text=order), True
        if heard.text and (self.mode == "push" or self._awake_for > 0):
            self._awake_for = 0.0
            return heard, False
        return None, False


def _onset(sound: np.ndarray, at: int) -> int:
    """Where the sound that leads up to `at` began. The detector is sure of a voice only when it is well under way: of
    “open Notepad” it noticed the second word."""
    frames = sound[at % _STEP : at].reshape(-1, _STEP)[-_ROOM:]
    if not len(frames):
        return at
    level = 10 * np.log10((frames.astype(np.float64) ** 2).mean(axis=1) + 1e-10)
    begin = last = len(level)
    for frame in np.flatnonzero(level > np.percentile(level, 20) + _ABOVE)[::-1]:
        if begin - frame > _GAP or last - frame > _BACK:
            break
        begin = int(frame)
    return at - (last - begin) * _STEP


# How sure the detector of its name is that NEXUS was called, from 0 to 1: more likely than not, and hardly in doubt.
HALF_SURE, NEARLY_SURE = 0.5, 0.85
# "Nexus" is often written as another word that sounds like it. These count only before a clear order.
_MAYBE = ("next", "next is", "nex", "nexa", "nixes", "texas")
# What may come before the name in a call, in the three languages and as the hearing writes it.
_CALLING = frozenset(
    re.findall(
        r"\w+",
        """hey hi hello ok okay oh a ah ay eh he hei hay ey ya yo wake up week weak make walk woke now
        bonjour salut dis reveille reveil toi fi9 fik fiq fick fique feek feq fic
        هاي هي ها آ أ ا اه آه يا أيا فيق فيك فايق سلام اوكي أوكي ويك اب نوض""",
    )
)


# What stands before the name when it is talked about, and nobody is called.
_ABOUT = frozenset(
    re.findall(
        r"\w+",
        """know knows knew called name named is was about like likes with for of from saw see watched met love ask
        connais connait appelle est cest vu voir avec pour de du sur comme aime parle chez
        kan3ref kat3ref chft smito smitou dyal m3a 3la b7al
        كنعرف كتعرف كيعرف شفت سميتو ديال مع على بحال""",
    )
)


# The name as the hearing for Darija writes it: in Arabic letters, or as a word that it resembles.
_WRITTEN = ("jarfis", "gerfis", "jarface", "jarubis", "charvis")
_IN_ARABIC = ("جارفيس", "جرفيس", "جافيس", "نيكسوس", "نكسس")


# “Jarvis, stop” said in one breath is one word to the hearing, and the name alone would be a call.
_NAME_AND_STOP = re.compile(r"(?i)\b(jarvis)t(?:o|op|opp|a|ock)\b")


def _is_name(word: str, like: float) -> bool:
    if is_arabic(word):
        # `جاري` is a neighbour, and only one letter further away than this.
        return max(fuzz.ratio(word, name) for name in _IN_ARABIC) >= 83
    return max(fuzz.ratio(word, name) for name in (*WAKE_WORDS, *_WRITTEN)) >= like


def _name_at(words: list[str]) -> tuple[int, int] | None:
    """Where the name is among the first words, and in how many words it was written: “Jarvis”, or “jar vis”."""
    for index, word in enumerate(words[:3]):
        if _is_name(word, 80):
            return index, 1
        pair = "".join(words[index : index + 2])
        if not is_arabic(word) and max(fuzz.ratio(pair, name) for name in WAKE_WORDS) >= 83:
            return index, 2
    return None


class Addressed(NamedTuple):
    """A sentence without the name of NEXUS, and whether the name was in it."""

    order: str
    name: Literal["no", "maybe", "yes"]
    # The name came last: “stop, Jarvis”. What stands before it may also be “hey” as the hearing wrote it.
    last: bool = False


def addressed(text: str) -> Addressed:
    """What is asked of NEXUS in a sentence that has its name in it. Small hearing mistakes are forgiven.

    `Hey, Nexus, open Chrome`, `Open Chrome, Jarvis` and `Can you, Jarvis, open Chrome` ask for the same."""
    text = _NAME_AND_STOP.sub(r"\1, stop", text)
    pieces = list(re.finditer(r"[^\W_]+", text))
    words = [fold(piece.group()) for piece in pieces]
    if name := _name_at(words):
        first, last = name[0], min(sum(name), len(pieces)) - 1
        if last + 1 < len(pieces):
            return Addressed(text[pieces[last].end() :].strip(_EDGES), "yes")
        before = "" if all(word in _CALLING for word in words[:first]) else text[: pieces[first].start()]
        return Addressed(before.strip(_EDGES), "yes", last=True)
    if words and words[0] in _MAYBE:
        both = " ".join(words[:2]) in _MAYBE and len(pieces) > 1
        return Addressed(text[pieces[1 if both else 0].end() :].strip(_EDGES), "maybe")
    for at in range(len(words) - 1, 2, -1):
        if not _is_name(words[at], 83):
            continue
        before, after = text[: pieces[at].start()], text[pieces[at].end() :]
        if at + 1 == len(words):
            return Addressed(before.strip(_EDGES), "yes", last=True)
        begin = at
        while begin and words[begin - 1] in _CALLING:
            begin -= 1
        if begin < at or re.search(r"[.!?…؟]\s*$", before):
            # Something was said to somebody else, and then “Jarvis, …”.
            return Addressed(after.strip(_EDGES), "yes")
        if re.search(r"[,،]\s*$", before) or re.match(r"\s*[,،]", after):
            return Addressed(f"{before.rstrip(_EDGES)} {after.strip(_EDGES)}", "yes")
        break  # it is talked about: “I saw Jarvis yesterday”
    return Addressed("", "no")


def after_wake_word(text: str) -> tuple[str, Literal["no", "maybe", "yes"]]:
    """`Hey, Nexus, open Chrome` → (`open Chrome`, yes)."""
    return addressed(text)[:2]


def is_call(text: str, sure: float) -> bool:
    """Whether the hearing found the name in a sound of which the small detector was only so `sure`, from 0 to 1.

    The sound ends where the detector thought that it was called, and there the name is, once or twice: a hearing that
    expects a name makes a row of them of some noises. What stands before it is a television, or what an accent makes of
    “hey”, and does not matter, unless it is a word with which people talk about somebody: “Do you know Jarvis?” calls
    nobody, as long as the detector was not nearly sure. A name with nothing before it may be a noise as well, so the
    detector has to be half sure of it.

    Or the order has begun in the same breath: “Hey Jarvis, what is the”. Then the name begins a sentence, or follows a word
    such as “hey”.
    """
    words = [fold(word) for word in re.findall(r"[^\W_]+", text)]
    names = [_is_name(word, 80) for word in words]
    if sum(names) > 2:
        return False
    if names and names[-1]:
        before = words[: len(words) - (2 if names[-2:] == [True, True] else 1)]
        return sure >= NEARLY_SURE or before[-1] not in _ABOUT if before else sure >= HALF_SURE
    return any(_begins_with_a_call(sentence, sure) for sentence in re.split(r"[.!?…]+", text))


def _begins_with_a_call(sentence: str, sure: float) -> bool:
    words = [fold(word) for word in re.findall(r"[^\W_]+", sentence)]
    name = _name_at(words)
    if name is None or not all(word in _CALLING for word in words[: name[0]]):
        return False
    return name[0] > 0 or sure >= HALF_SURE


def letters_at(pace: float | None) -> int:
    """The same for a voice that makes a piece whole before it is heard. `pace` is its seconds of work for one of sound."""
    return 40 if pace is None or pace < 0.3 else 26 if pace < 0.6 else 20


def trimmed(sound: np.ndarray, rate: int, text: str = "") -> np.ndarray:
    parts = [*as_it_comes([sound], rate, text)]
    return np.concatenate(parts) if parts else sound


def as_it_comes(parts: Iterable[np.ndarray], rate: int, text: str = "") -> Iterator[np.ndarray]:
    """A sentence without the silence the voice puts around it, which made every answer begin half a second late.

    What follows the last sound is the pause that belongs there: a short one where the text goes on after a comma. More
    silence than that is kept back until something is said behind it. Then it was a pause in the middle.
    """
    size = max(1, rate // 100)
    pause = int((_BREATH if text.rstrip().endswith((",", ";", ":")) else _PAUSE_AFTER) * rate)
    held, loudest, quiet, begun = np.zeros(0, np.float32), 0.0, 0, False
    for part in parts:
        sound = np.concatenate([held, part])
        frames = sound[: len(sound) - len(sound) % size].reshape(-1, size)
        loud = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1)) if len(frames) else np.zeros(0)
        loudest = max(loudest, float(loud.max(initial=0.0)))
        voiced = np.flatnonzero(loud > max(1e-4, 0.01 * loudest))
        begin = end = 0
        if len(voiced):
            begin = 0 if begun else max(0, int(voiced[0]) * size - int(_LEAD * rate))
            last = (int(voiced[-1]) + 1) * size
            end, begun = min(frames.size, last + pause), True
            quiet = end - last
        elif begun:
            end = min(frames.size, pause - quiet)
            quiet += end
        if end > begin:
            yield sound[begin:end]
        held = sound[end:]
    if not begun:
        yield held
    elif quiet < pause:
        # A voice that ends sooner than its pause is given the rest of it.
        rest = held[: pause - quiet]
        yield np.concatenate([rest, np.zeros(pause - quiet - len(rest), np.float32)])


_EDGES = " ,.!?;:-–،؛؟"


_SIZES = {"K": ("kilobyte", "kilo"), "M": ("megabyte", "méga"), "G": ("gigabyte", "giga"), "T": ("terabyte", "téra")}


def _size(found: re.Match[str], french: bool) -> str:
    """“84 KB/s”, as it is said."""
    many, unit, octet, a_second = found.groups()
    if octet == "o" and not french:
        return found[0]  # “3 Go files” are written in Go
    said = f"{many} {_SIZES[unit][french]}{'' if many == '1' else 's'}"
    return said + (" par seconde" if french else " a second") if a_second else said


def spoken(text: str, language: str) -> str:
    """Written signs as words, so a voice does not trip over them."""
    french = language != "en"
    text = re.sub(r"https?://\S+", "un lien" if french else "a link", text)
    text = re.sub(r"\[\d+\]", "", text)
    if not french:
        text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 1,250 is no fraction
    text = re.sub(r"\s?%", " pour cent" if french else " percent", text)
    text = re.sub(r"(\d[\d.,]*)\s?([KMGT])(B|o)(/s)?\b", lambda found: _size(found, french), text)
    text = re.sub(r"\bPostgreSQL\b", "Postgres", text)
    # A port is read in pairs: "fifty-four thirty-two". Round ones such as 3000 stay whole.
    text = re.sub(r"(?i)(\bport\s)(\d\d)(?!00\b)(\d\d)\b", r"\1\2 \3", text)
    text = re.sub(r"(\d)[.,](\d)", r"\1 virgule \2" if french else r"\1 point \2", text)
    if language == "ary":
        text = without_quotes(text)
    return re.sub(r"[“”«»*_`#]", "", text).strip()
