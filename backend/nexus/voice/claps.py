"""Hears two claps, and tells them from knocks, typing, coughs and applause.

Every sudden sound is looked at for a fifth of a second. A very small network says how much it is like a clap,
and two of them that sound alike, with silence before and after, are a signal. The network learned from
claps made of noise and physics and from real rooms, and was tested on real hands: see `scripts/wake`.
"""

import threading
from collections import deque
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from nexus.voice.wake import MODELS, RATE, Head

_HOP, _FRAME = 80, 160  # 5 ms steps, 10 ms long
_EDGES = (100, 250, 500, 800, 1200, 1800, 2600, 3600, 5000, 6500, 8001)
_HERTZ = np.fft.rfftfreq(_FRAME, 1 / RATE)
_BANDS = np.stack([(low <= _HERTZ) & (high > _HERTZ) for low, high in pairwise(_EDGES)])
_MIDDLE = slice(3, 8)
_BEFORE, _AFTER = 12, 30  # hops of a look: 60 ms before the peak and 150 ms after it
_ROOM = 60  # hops that say how loud the room is, 300 ms
_GAP = (28, 130)  # 140 to 650 ms between two claps
_SILENCE_BEFORE, _SILENCE_AFTER = 200, 76  # a second, and 380 ms. A clock, a keyboard and applause go on
_ECHO = 24  # hops in which a softer sound is still the same one
_QUIETER = 14  # decibels below the claps, where a sound no longer counts

Rows = np.ndarray[Any, np.dtype[np.float64]]


@dataclass(frozen=True, slots=True)
class Sound:
    at: int
    level: float
    look: np.ndarray[Any, np.dtype[np.float32]]
    """`(42, 10)`: hops by bands, in tens of decibels below the peak."""


class Sounds:
    """Finds what begins suddenly."""

    def __init__(self) -> None:
        self._sound = np.zeros(0, np.int16)
        self._rows: Rows = np.full((_ROOM + _AFTER, len(_BANDS)), -90.0)
        self._last: Sound | None = None
        self.now = 0

    def hear(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> list[tuple[int, Sound | None]]:
        """For every hop, what began there. A hop is reported 150 ms later, when what follows it is known."""
        self._sound = np.concatenate([self._sound, sound])
        count = (len(self._sound) - _FRAME) // _HOP + 1
        if count < 1:
            return []
        frames = np.lib.stride_tricks.sliding_window_view(self._sound, _FRAME)[::_HOP][:count]
        self._sound = self._sound[count * _HOP :]
        power = np.abs(np.fft.rfft(frames * _TAPER)) ** 2
        self._rows = np.concatenate([self._rows, 10 * np.log10(power @ _BANDS.T + 1e-10)])
        middle = 10 * np.log10((10 ** (self._rows[:, _MIDDLE] / 10)).sum(axis=1))
        found = []
        for here in range(_ROOM, len(self._rows) - _AFTER):
            self.now += 1
            found.append((self.now, self._begins(middle, here)))
        self._rows = self._rows[-(_ROOM + _AFTER) :]
        return found

    def _begins(self, middle: Rows, here: int) -> Sound | None:
        now = float(middle[here])
        if now < -58 or now < middle[here - 1] or now < middle[here + 1 : here + 5].max():
            return None
        if self._last and self.now - self._last.at <= _ECHO and now < self._last.level + 6:
            return None
        if now - max(middle[here - 8 : here - 2].min(), np.median(middle[here - _ROOM : here - 2])) < 9:
            return None
        look = np.clip(self._rows[here - _BEFORE : here + _AFTER] - now, -60, 6) / 10
        self._last = Sound(self.now, now, look.astype(np.float32))
        return self._last


_TAPER = np.hanning(_FRAME) / 32768 / 40


class Claps:
    def __init__(self, sensitivity: float = 0.5, folder: Path = MODELS) -> None:
        """`sensitivity` goes from 0, only clear claps nearby, to 1, soft or far ones too."""
        ease = min(1.0, max(0.0, sensitivity))
        self._sure = float(np.interp(ease, (0, 0.5, 1), (1.5, -0.5, -2.0)))
        self._level = float(np.interp(ease, (0, 0.5, 1), (-30, -44, -52)))
        self._alike = float(np.interp(ease, (0, 0.5, 1), (0.82, 0.75, 0.65)))
        self._folder = folder
        self._lock = threading.Lock()
        self.forget()

    @cached_property
    def _head(self) -> Head:
        return Head.load(self._folder / "claps.npz")

    def forget(self) -> None:
        with self._lock:
            self._sounds = Sounds()
            self._heard: deque[Sound] = deque(maxlen=9)

    def hear(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> bool:
        """True when a pair of claps has just been followed by silence."""
        with self._lock:
            heard = False
            for now, began in self._sounds.hear(sound):
                if began:
                    if self._heard and began.at - self._heard[-1].at <= _ECHO:
                        self._heard.pop()  # fingers that touched just before the palms
                    self._heard.append(began)
                elif self._heard and now - self._heard[-1].at == _SILENCE_AFTER - _AFTER:
                    heard = self._is_pair() or heard
            return heard

    def _is_pair(self) -> bool:
        last = self._heard[-1]
        near = [sound for sound in self._heard if last.at - sound.at <= _GAP[1] + _SILENCE_BEFORE]
        # A keyboard far behind the claps does not break the silence around them.
        top = max(sound.level for sound in near)
        loud = [sound for sound in self._heard if sound.level > top - _QUIETER]
        if len(loud) < 2 or loud[-1] is not last:
            return False
        first = loud[-2]
        if (
            not _GAP[0] <= last.at - first.at <= _GAP[1]
            or abs(first.level - last.level) > 11
            or min(first.level, last.level) < self._level
            or (len(loud) > 2 and first.at - loud[-3].at < _SILENCE_BEFORE)
        ):
            return False
        # The same two hands: the start of the second sounds like the start of the first.
        one, two = (sound.look[_BEFORE - 2 : _BEFORE + 12].ravel() for sound in (first, last))
        if float(np.corrcoef(one, two)[0, 1]) < self._alike:
            return False
        chance = np.clip(self._head.scores(np.stack([first.look, last.look]))[:, 0], 1e-4, 1 - 1e-4)
        signs = np.log(chance / (1 - chance))
        return bool(signs.mean() > self._sure and signs.min() > -4)
