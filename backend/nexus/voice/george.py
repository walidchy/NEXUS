"""George: a British man, for English.

It is one of the voices of Kokoro-82M by hexgrad (Apache-2.0), in the smallest form that is as good as the whole of it,
92 MB. It runs through the same engine as the detectors, and says a sentence in two thirds of the time it takes to hear
it on a slow processor with two threads. It speaks English and nothing else.

**A sentence is heard before it is made.** What the network does falls into two parts. The first decides how the whole
sentence is said, and takes a tenth of the time. The second turns that into sound, and is done from the beginning to the end,
in pieces: while one is heard, the next is made. In one place it looks at the whole sentence all the same, to bring every
sound to a common loudness inside. These numbers are known well enough before there is any sound, from what the first part
says (`models/george.npz`, made by `scripts/voice/george.py`). A word or two are made at once, and need none of that.
"""

import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

from nexus.infrastructure import hardware
from nexus.infrastructure.downloads import Downloads
from nexus.voice.cutting import TOLD, Network, told
from nexus.voice.pronounce import Pronunciation

RATE = 24_000
# He is louder than the other voices by three decibels.
_LEVEL = 0.7
# So many signs the voice reads at once. A longer sentence is said in two breaths.
_AT_ONCE = 480
_A_BREATH = re.compile(r"(?<=[.!?;:,]) |(?<=\w) ")

# Where the network is cut: the sentence as the voice will say it, its melody, and the manner it is said in.
SAID, MELODY = "/decoder/decoder/decode.3/Div_4_output_0", "/decoder/decoder/generator/Concat_3_output_0"
_MANNER, _SOUND = "/decoder/Slice_output_0", "waveform"
_STEP = 300  # samples of sound for one step of the sentence
_A_SECOND = RATE // _STEP
_FINER = 60  # steps of the melody for one of the sentence
_AROUND = 4  # steps on both sides that a piece needs to know, and that belong to its neighbours
_FIRST, _LEAST, _MOST = 64, 40, 160  # steps that are made at a time
_SHORT = 150  # up to so many a sentence is made in one piece, which takes hardly longer
_SPARE = 0.2  # seconds by which the next piece has to be there sooner than it is needed
# A computer does not stay as fast as it was a moment ago: a browser begins to play, a model reads. On a real Windows a
# piece came a tenth to half a second late in thirteen sentences of thirty, with what was measured taken as it was.
_SLOWER = 1.5
_NUMBERS = Path(__file__).parent / "models" / "george.npz"


class George:
    pack = "voice-george"

    def __init__(self, downloads: Downloads) -> None:
        self._downloads = downloads
        self._mind: Any = None
        self._mouth: Any = None
        self._loudness: Loudness | None = None
        self._voice = np.zeros((0, 1, 256), np.float32)
        self._signs: dict[str, int] = {}
        self._pronounce: Pronunciation | None = None
        # Seconds of work for a second of sound, once some was made.
        self.pace: float | None = None

    @property
    def ready(self) -> bool:
        return self._downloads.ready(self.pack)

    @property
    def loaded(self) -> bool:
        return self._mouth is not None

    def load(self) -> None:
        if self._mouth is not None:
            return
        import onnxruntime

        folder = self._downloads.path("george")
        options = onnxruntime.SessionOptions()
        # Somebody waits for the first sentence, so up to four cores share it. That lasts as long as the sentence.
        options.intra_op_num_threads, options.inter_op_num_threads = hardware.hands(), 1
        # Threads that wait for the next sentence at full speed keep a processor busy for nothing. Memory that is kept
        # for it is three times what the voice needs.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_cpu_mem_arena = False
        self._signs = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        self._voice = np.fromfile(folder / "voices" / "bm_george.bin", np.float32).reshape(-1, 1, 256)
        self._pronounce = Pronunciation(self._downloads.path("english-words") / "lexicon-gb-en.txt")
        self._loudness = Loudness(_NUMBERS)
        whole, cut = Network((folder / "onnx" / "model_quantized.onnx").read_bytes()), [SAID, MELODY, _MANNER]
        parts = whole.between([], cut), whole.between(cut, [_SOUND], self._loudness.names)
        del whole
        self._mind, self._mouth = (
            onnxruntime.InferenceSession(part, options, providers=["CPUExecutionProvider"]) for part in parts
        )

    def close(self) -> None:
        self._mind = self._mouth = self._pronounce = self._loudness = None

    def say(self, text: str, speed: float = 1.0) -> np.ndarray:
        """The samples of a text, `RATE` of them a second."""
        said = [*self.begin(text, speed)]
        return np.concatenate(said) if said else np.zeros(0, np.float32)

    def begin(self, text: str, speed: float = 1.0) -> Iterator[np.ndarray]:
        """The same from the beginning to the end, in pieces. Whoever plays each of them as soon as it is there hears no
        gap: where the computer is slower than the voice, the first one comes later."""
        self.load()
        assert self._pronounce is not None
        ahead = _Ahead()
        for part in in_breaths(self._pronounce(text)):
            for piece in self._breath(part, speed, ahead):
                yield _LEVEL * piece

    def _breath(self, sounds: str, speed: float, ahead: "_Ahead") -> Iterator[np.ndarray]:
        signs = [self._signs[sign] for sign in sounds if sign in self._signs]
        if not signs:
            return
        assert self._loudness is not None
        # How a voice sounds depends a little on how much it has to say.
        manner = self._voice[min(len(signs), len(self._voice) - 1)]
        said, melody, manner = self._mind.run(
            None,
            {
                "input_ids": np.array([[0, *signs, 0]], np.int64),
                "style": manner,
                "speed": np.array([speed], np.float32),
            },
        )
        whole, at, held = said.shape[2], 0, list[np.ndarray]()
        first = _FIRST if whole > _SHORT else whole
        # A word or two are made at once. Nothing has to be told then: the network sees all of it.
        given = {_MANNER: manner, TOLD: np.array([whole > first]), **self._loudness.of(said, melody)}
        while at < whole:
            end = min(whole, at + (_next(ahead.seconds, self.pace) if ahead.seconds > 0 and at else first))
            low, high = max(0, at - _AROUND), min(whole, end + _AROUND)
            began = time.perf_counter()
            heard = self._mouth.run(
                None,
                {SAID: said[:, :, low:high], MELODY: melody[:, :, _FINER * low : _FINER * high + 1], **given},
            )
            took = (time.perf_counter() - began) * _A_SECOND / (high - low)
            self.pace = took if self.pace is None else self.pace + 0.4 * (took - self.pace)
            sound = np.asarray(heard[0], np.float32).reshape(-1)
            held.append(sound[_STEP * (at - low) : _STEP * (end - low)])
            at = end
            made = np.concatenate(held)
            # The silence at its beginning is cut off, so it wins no time.
            seconds = (len(made) - (0 if ahead.seconds > 0 else _silence(made))) / RATE
            if ahead.seconds > 0 or _may_begin(seconds, (whole - at) / _A_SECOND, self.pace):
                ahead.add(seconds)
                yield made
                held = []


class _Ahead:
    """How many seconds of sound were given to whoever plays them, and are not heard yet."""

    def __init__(self) -> None:
        self._over = 0.0

    @property
    def seconds(self) -> float:
        return self._over - time.perf_counter()

    def add(self, seconds: float) -> None:
        self._over = max(self._over, time.perf_counter()) + seconds


def _next(ahead: float, pace: float | None) -> int:
    """How many steps to make now: as many as there is time for, before what is made has been heard."""
    room = (ahead - _SPARE) / max(_SLOWER * (pace or 1.0), 0.05) * _A_SECOND - 2 * _AROUND
    return int(min(max(room, _LEAST), _MOST))


def _may_begin(ahead: float, left: float, pace: float) -> bool:
    """Whether what is made may be heard now, without a gap before the rest is there."""
    slower = _SLOWER * pace * (1 + 2 * _AROUND / _LEAST)
    return not left or ahead >= slower * min(left, _LEAST / _A_SECOND) + _SPARE + max(0.0, slower - 1) * left


def _silence(sound: np.ndarray) -> int:
    """So many samples at the beginning in which nothing is said."""
    loud = np.flatnonzero(np.abs(sound) > 0.02)
    return int(loud[0]) if len(loud) else len(sound)


def summary(said: np.ndarray, melody: np.ndarray) -> np.ndarray:
    """What a sentence is like on average, before there is any sound of it."""
    return np.concatenate([said[0].mean(1), said[0].std(1), melody[0].mean(1), melody[0].std(1)])


def known(size: int, turned: np.ndarray) -> np.ndarray:
    return np.array([1.0, 100 / size, np.log(size), *turned], np.float32)


class Loudness:
    """What the second part of the network would only know after it has made the whole sentence: of every channel the mean,
    and how far it moves around it."""

    def __init__(self, file: Path) -> None:
        with np.load(file) as numbers:
            self.names = [str(name) for name in numbers["names"]]
            self._ends = np.cumsum(numbers["sizes"])[:-1]
            self._squares = np.repeat(numbers["squares"], numbers["sizes"])
            self._mean, self._spread, self._scale = numbers["mean"], numbers["spread"], numbers["scale"]
            self._turn, self._fit = numbers["turn"].astype(np.float32), numbers["fit"].astype(np.float32)

    def numbers(self, size: int, seen: np.ndarray) -> np.ndarray:
        fitted = known(size, ((seen - self._mean) / self._spread) @ self._turn) @ self._fit
        numbers = np.where(self._squares, np.exp(np.minimum(fitted, 30)), fitted * self._scale)
        return np.asarray(numbers, np.float32)

    def of(self, said: np.ndarray, melody: np.ndarray) -> dict[str, np.ndarray]:
        numbers = np.split(self.numbers(said.shape[2], summary(said, melody)), self._ends)
        return {told(name): part[None, :, None] for name, part in zip(self.names, numbers, strict=True)}


def in_breaths(sounds: str) -> list[str]:
    """A text that is too long for one breath, cut behind a full stop or a comma, or between two words at last."""
    parts: list[str] = []
    while len(sounds) > _AT_ONCE:
        cuts = [found.end() for found in _A_BREATH.finditer(sounds, 0, _AT_ONCE)]
        stops = [cut for cut in cuts if sounds[cut - 2] in ".!?;:," and cut > _AT_ONCE // 3]
        cut = (stops or cuts or [_AT_ONCE])[-1]
        parts.append(sounds[:cut].strip())
        sounds = sounds[cut:]
    return [*parts, sounds.strip()] if sounds.strip() else parts
