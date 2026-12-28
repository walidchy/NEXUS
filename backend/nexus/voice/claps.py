"""Hears two claps, and tells them from knocks, typing, coughs and applause.

Every sudden sound is looked at for a fifth of a second, and a very small network says how much it is like a clap.
It learned that from recordings of several hundred people, played as they would sound in other rooms, near and far
from other microphones. Two such sounds are two claps when both together are sure enough, when they are about as
loud as each other, follow each other the way people clap twice, and nothing as loud comes before, between or right
after them. That last part is written down and not learned: a network that also weighed the pairs knew the claps it
was taught better, and those of strangers worse. `scripts/wake` holds the training and its results.
"""

import threading
from collections import deque
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

import numpy as np

from nexus.voice.wake import MODELS, RATE, Head

_HOP, _FRAME = 80, 160  # 5 ms steps, 10 ms long
_EDGES = (100, 250, 500, 800, 1200, 1800, 2600, 3600, 5000, 6500, 8001)
_HERTZ = np.fft.rfftfreq(_FRAME, 1 / RATE)
_BANDS = np.stack([(low <= _HERTZ) & (high > _HERTZ) for low, high in pairwise(_EDGES)])
_MIDDLE = slice(3, 8)
_BEFORE, _AFTER = 12, 30  # hops of a look: 60 ms before the peak and 150 ms after it
_ROOM = 60  # hops that say how loud the room is, 300 ms
_GAP = (24, 150)  # 120 to 750 ms between two claps
_BEFORE_THEM = 200  # hops before a pair that are looked at, a second
_AFTER_THEM = 46  # the fewest hops after a pair before it is weighed. In a rhythm, the third clap has come by then
_ECHO = 24  # hops in which a softer sound is still the same one
_WEAKEST = -1.5  # one of the two may be a poor clap, and not something else
_NEARLY = -0.7  # from here on, one time in three, a pair that was not taken is worth a word
_NOTHING = -40.0  # decibels below the claps: as good as silence
_KEPT = 900  # hops after which a sound is forgotten
_QUIET_AFTER = 200  # hops, a second, in which the same claps are not counted again

Rows = np.ndarray[Any, np.dtype[np.float64]]
Against = Literal["unlike", "apart", "before", "between", "after", "room", ""]
"""They do not sound like claps, one is much louder than the other, something as loud came before, between or after them,
or the room is nearly as loud."""


@dataclass(frozen=True, slots=True)
class Judged:
    """A sudden sound, and how much it is like a clap: 0 is as likely as not, 3 nineteen times in twenty."""

    sound: "Sound"
    sure: float


@dataclass(frozen=True, slots=True)
class Pair:
    """Two sudden sounds, and what speaks for and against two claps. Loudness in decibels."""

    sure: float
    """Both together, on the scale of `Judged`."""
    weaker: float
    apart: float
    """How much louder one is than the other."""
    before: float
    """The loudest other sound of the second before them, against the softer of the two."""
    between: float
    after: float
    room: float

    def against(self, needed: float) -> Against:
        """What speaks against two claps, or nothing."""
        if self.sure <= needed or self.weaker <= _WEAKEST:
            return "unlike"
        if self.apart >= 20:
            return "apart"
        if self.before >= 1:
            return "before"
        if self.between >= -4:
            return "between"
        if self.after >= -6:
            return "after"
        return "room" if self.room >= -12 else ""

    def claps(self, needed: float) -> bool:
        return not self.against(needed)


@dataclass(frozen=True, slots=True)
class Sound:
    at: int
    level: float
    look: np.ndarray[Any, np.dtype[np.float32]]
    """`(42, 10)`: hops by bands, in tens of decibels below the peak."""
    room: float
    """How loud it was just before."""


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
        room = float(np.median(middle[here - _ROOM : here - 2]))
        if now - max(float(middle[here - 8 : here - 2].min()), room) < 9:
            return None
        look = np.clip(self._rows[here - _BEFORE : here + _AFTER] - now, -60, 6) / 10
        self._last = Sound(self.now, now, look.astype(np.float32), room)
        return self._last


_TAPER = np.hanning(_FRAME) / 32768 / 40


class Claps:
    def __init__(self, sensitivity: float = 0.5, folder: Path = MODELS) -> None:
        """`sensitivity` goes from 0, only what cannot be anything else, to 1, whatever may be two claps."""
        needed = float(np.interp(min(1.0, max(0.0, sensitivity)), (0, 0.5, 1), (0.8, 0.6, 0.4)))
        self._needed = float(np.log(needed / (1 - needed)))
        self._folder = folder
        self._lock = threading.Lock()
        self.missed: tuple[Pair, Against] | None = None
        """What was nearly two claps in the sound that came last, and what spoke against it."""
        self.forget()

    @cached_property
    def _clap(self) -> Head:
        return Head.load(self._folder / "claps.npz")

    def forget(self) -> None:
        with self._lock:
            self._sounds = Sounds()
            self._heard: deque[Judged] = deque()
            self._due: list[tuple[int, Judged, Judged]] = []
            self._woke = -_KEPT

    def hear(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> bool:
        """True when a pair of claps has just been followed by silence."""
        heard, self.missed = False, None
        for now, pair in self.weigh(sound):
            against = pair.against(self._needed)
            if against and pair.sure > _NEARLY:
                self.missed = pair, against
            elif not against and now - self._woke > _QUIET_AFTER:
                self._woke, heard = now, True
        return heard

    def weigh(self, sound: np.ndarray[Any, np.dtype[np.int16]]) -> list[tuple[int, Pair]]:
        """Every two sudden sounds that may be two claps, at the moment when it is known what followed them."""
        with self._lock:
            weighed = []
            for now, began in self._sounds.hear(sound):
                if began:
                    self._add(began)
                while self._heard and now - self._heard[0].sound.at > _KEPT:
                    self._heard.popleft()
                weighed += [(now, self._pair(first, last)) for due, first, last in self._due if due == now]
                self._due = [entry for entry in self._due if entry[0] > now]
            return weighed

    def _add(self, began: Sound) -> None:
        if self._heard and began.at - self._heard[-1].sound.at <= _ECHO:
            # Fingers that touched just before the palms.
            mistaken = self._heard.pop()
            self._due = [entry for entry in self._due if entry[2] is not mistaken]
        chance = float(np.clip(self._clap.scores(began.look[None])[0, 0], 1e-4, 1 - 1e-4))
        last = Judged(began, float(np.log(chance / (1 - chance))))
        before = [entry for entry in self._heard if _GAP[0] <= began.at - entry.sound.at <= _GAP[1]]
        self._heard.append(last)
        if before:
            first = max(before, key=lambda entry: entry.sound.level)
            wait = max(_AFTER_THEM, int(1.15 * (began.at - first.sound.at)))
            self._due.append((began.at + wait, first, last))

    def _pair(self, first: Judged, last: Judged) -> Pair:
        one, two = first.sound, last.sound
        softer = min(one.level, two.level)
        others = [entry.sound for entry in self._heard if entry is not first and entry is not last]

        def loudest(begin: int, end: int) -> float:
            return max((sound.level - softer for sound in others if begin < sound.at < end), default=_NOTHING)

        return Pair(
            sure=(first.sure + last.sure) / 2,
            weaker=min(first.sure, last.sure),
            apart=abs(one.level - two.level),
            before=loudest(one.at - _BEFORE_THEM, one.at),
            between=loudest(one.at, two.at),
            after=loudest(two.at, two.at + _KEPT),
            room=one.room - softer,
        )
