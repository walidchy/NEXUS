"""Hears a wake phrase, all day, for about two hundredths of one processor core.

Every 80 ms, sound becomes a picture of how loud each pitch is. A small network by Google turns the picture
into 96 numbers that describe speech, and a head trained for NEXUS says how much the last two seconds of them
look like a wake phrase. `scripts/wake` holds the training and its results.

Nothing is recorded. Sound older than three seconds no longer exists.
"""

import threading
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np

MODELS = Path(__file__).parent / "models"
# “Hey Jarvis”, “Wake up Jarvis” and “Hey NEXUS” in one file, and “Fi9 Jarvis”, which was trained later, in another.
DETECTORS = ("wake.npz", "fi9.npz")
RATE = 16_000
STEP = 1_280
"""Samples between two looks."""
WINDOW = 16
"""Embeddings in one look."""
_HOP, _FRAME, _TALL, _LONG = 160, 512, 32, 76
SPAN = (_LONG - 1) * _HOP + _FRAME
"""Samples behind one embedding."""
_FLOOR = 10.0  # decibels. Below it there is only the microphone itself.

Array = np.ndarray[Any, np.dtype[np.float32]]


class Ears:
    """What every phrase shares: sound in, embeddings out. Live or afterwards, the numbers are the same."""

    def __init__(self, folder: Path = MODELS) -> None:
        self._folder = folder

    @cached_property
    def _network(self) -> Any:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.log_severity_level = 3
        return onnxruntime.InferenceSession(
            str(self._folder / "embedding.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def pictures(self, sound: np.ndarray[Any, Any]) -> Array:
        """One row of 32 pitches every 10 ms, from 16-bit samples."""
        count = (len(sound) - _FRAME) // _HOP + 1
        if count < 1:
            return np.zeros((0, _TALL), np.float32)
        frames = np.lib.stride_tricks.sliding_window_view(sound, _FRAME)[::_HOP][:count] * _TAPER
        power = np.abs(np.fft.rfft(frames)) ** 2
        loudness = 10 * np.log10(np.maximum(power @ _PITCHES, 1e-10))
        return np.asarray(np.maximum(loudness, _FLOOR) / 10 + 2, np.float32)

    def embed(self, pictures: Array) -> Array:
        """`(n, 76, 32)` pictures to `(n, 96)` numbers."""
        found = self._network.run(None, {self._network.get_inputs()[0].name: pictures[..., None]})[0]
        return np.asarray(found, np.float32).reshape(len(pictures), 96)

    def embeddings(self, sound: np.ndarray[Any, Any]) -> Array:
        """All of a recording at once, one row every 80 ms."""
        rows = self.pictures(sound)
        each = STEP // _HOP
        starts = range(_LONG % each, len(rows) - _LONG + 1, each)  # where a live look would begin
        if not len(starts):
            return np.zeros((0, 96), np.float32)
        return np.concatenate(
            [
                self.embed(np.stack([rows[at : at + _LONG] for at in starts[n : n + 32]]))
                for n in range(0, len(starts), 32)
            ]
        )


def _pitches() -> np.ndarray[Any, np.dtype[np.float64]]:
    """32 overlapping bands from 60 to 3800 Hz, evenly spaced to the ear."""

    def ear(hertz: float) -> float:
        return hertz * 3 / 200 if hertz < 1000 else 15 + np.log(hertz / 1000) * 27 / np.log(6.4)

    def hertz(place: Any) -> Any:
        return np.where(place < 15, place * 200 / 3, 1000 * np.exp((place - 15) * np.log(6.4) / 27))

    edges = hertz(np.linspace(ear(60), ear(3800), _TALL + 2))
    here = np.linspace(0, RATE / 2, _FRAME // 2 + 1)[:, None]
    rising = (here - edges[:-2]) / np.diff(edges)[:-1]
    falling = (edges[2:] - here) / np.diff(edges)[1:]
    return np.asarray(np.maximum(0, np.minimum(rising, falling)) * 2 / (edges[2:] - edges[:-2]))


_PITCHES = _pitches()
_TAPER = np.pad(np.hanning(401)[:-1], (_FRAME - 400) // 2)


@dataclass(frozen=True, slots=True)
class Head:
    """Says how much a look resembles each phrase it was trained for, from 0 to 1.

    It may be several that learned apart from each other, one behind the other in each table. Then it is their mean: what
    only one of them takes for a call is rarely one."""

    names: tuple[str, ...]
    mean: Array
    scale: Array
    layers: tuple[tuple[Array, Array], ...]

    def scores(self, looks: Array) -> Array:
        """`(n, 16, 96)` to `(n, phrases)`."""
        value = ((looks - self.mean) / self.scale).reshape(len(looks), -1)
        for weights, bias in self.layers[:-1]:
            value = np.maximum(value @ weights + bias, 0)
        weights, bias = self.layers[-1]
        told = 1 / (1 + np.exp(-np.clip(value @ weights + bias, -30, 30)))
        return np.asarray(told if told.ndim == 2 else told.mean(axis=0), np.float32)

    def save(self, path: Path) -> None:
        parts = {
            f"{kind}{n}": part for n, pair in enumerate(self.layers) for kind, part in zip("wb", pair, strict=True)
        }
        np.savez_compressed(path, names=np.array(self.names), mean=self.mean, scale=self.scale, **parts)  # type: ignore[arg-type]

    @classmethod
    def load(cls, path: Path) -> "Head":
        with np.load(path) as store:
            count = sum(name.startswith("w") for name in store.files)
            return cls(
                tuple(str(name) for name in store["names"]),
                store["mean"].astype(np.float32),
                store["scale"].astype(np.float32),
                tuple((store[f"w{n}"].astype(np.float32), store[f"b{n}"].astype(np.float32)) for n in range(count)),
            )


def heads() -> list[Head]:
    """Every detector that is part of this build."""
    return [Head.load(MODELS / name) for name in DETECTORS if (MODELS / name).is_file()]


@dataclass(frozen=True, slots=True)
class Heard:
    phrase: str
    score: float
    sure: bool = True
    """Below the score that wakes NEXUS at once. What was said has to be read before it counts."""
    known: bool = False
    """There is more to it than its sound: it is read however often there was something to read."""
    early: bool = False
    """The detector was sure before the name was over, and it is read all the same. That has to wait for the end."""
    ago: float = 0.0
    """So many seconds ago. What may have been a phrase is told later than it was heard."""


class Listener:
    """Follows a microphone. Give it sound of any length, and it says when a phrase was heard."""

    # A phrase shows in several looks in a row. A door or a cough rarely does.
    _LOOKS, _NEEDED, _REST = 4, 2, 20
    # What may have been a phrase is given 0.4 seconds to become one, and then rests for a shorter time. With less, one clear
    # call in ten was told as a doubtful one, because its beginning had been.
    _WAIT, _PERHAPS_REST = 5, 10
    _LATE = _WAIT * STEP / RATE

    def __init__(
        self, ears: Ears, heads: list[Head], thresholds: dict[str, float], perhaps: dict[str, float] | None = None
    ) -> None:
        """From the score in `thresholds` on a phrase was heard, and from the one in `perhaps` on it may have been."""
        self._ears, self._heads = ears, heads
        self._names = [name for head in heads for name in head.names]
        self._thresholds = np.array([thresholds.get(name, 2.0) for name in self._names], np.float32)
        self._perhaps = np.array([(perhaps or {}).get(name, 2.0) for name in self._names], np.float32)
        self._lock = threading.Lock()
        self.forget()

    def forget(self) -> None:
        """Start again from silence."""
        quiet = _FLOOR / 10 + 2
        with self._lock:
            self._sound = np.zeros(0, np.int16)
            self._rows = np.full((_LONG, _TALL), quiet, np.float32)
            still = self._ears.embed(self._rows[None])
            self._seen = np.repeat(still, WINDOW, axis=0)
            self._recent = np.zeros((self._LOOKS, len(self._names)), np.float32)
            self._resting = self._waiting = 0
            self._near: Heard | None = None

    def hear(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> Heard | None:
        with self._lock:
            self._sound = np.concatenate([self._sound, sound])
            heard = None
            while len(self._sound) >= STEP + _FRAME - _HOP:
                # The last row of a look needs a little of the sound that follows it.
                heard = self._look(self._sound[: STEP + _FRAME - _HOP]) or heard
                self._sound = self._sound[STEP:]
            return heard

    def _look(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> Heard | None:
        rows = self._ears.pictures(sound)
        self._rows = np.concatenate([self._rows[len(rows) :], rows])
        self._seen = np.concatenate([self._seen[1:], self._ears.embed(self._rows[None])])
        scores = np.concatenate([head.scores(self._seen[None])[0] for head in self._heads])
        self._recent = np.concatenate([self._recent[1:], scores[None]])
        if self._resting:
            self._resting -= 1
            return None
        if heard := self._best(self._thresholds, True):
            return self._told(heard, self._REST)
        doubtful = self._best(self._perhaps, False)
        if self._near is None:
            self._near, self._waiting = doubtful, self._WAIT
            return None
        if doubtful and doubtful.score > self._near.score:
            self._near = doubtful
        self._waiting -= 1
        return None if self._waiting else self._told(replace(self._near, ago=self._LATE), self._PERHAPS_REST)

    def _best(self, thresholds: Array, sure: bool) -> Heard | None:
        ready = (self._recent > thresholds).sum(axis=0) >= self._NEEDED
        if not ready.any():
            return None
        best = int(np.argmax(np.where(ready, self._recent.max(axis=0), 0)))
        return Heard(self._names[best], round(float(self._recent[:, best].max()), 3), sure)

    def _told(self, heard: Heard, rest: int) -> Heard:
        self._resting, self._near = rest, None
        self._recent[:] = 0
        return heard
