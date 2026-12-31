"""Takes the voice of NEXUS out of what its microphone hears, so that a person can be heard over it.

NEXUS knows every sample it plays. What it does not know is how late each one comes back, what the loudspeaker and the
room make of it, and that the clocks of a loudspeaker and of a microphone do not run alike. All three are found while
it speaks:

    how late    `Lateness` compares the last half second of the microphone with what was played before it.
    the room    `Filter` learns the way from the loudspeaker to the microphone and takes away what came along it.
    the clocks  The correction of the filter that only turns what it has learned says how far they run apart.

What is left is a voice that the loudspeaker bent out of shape, and whoever speaks in the room. `Apart` tells the two
from each other. It learned that from recordings of some hundred real computers and telephones (`scripts/wake`).

While nothing is played, none of this runs. Sound is held for four seconds, in memory.
"""

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np

from nexus.infrastructure.sound import RATE, Pcm, Wave
from nexus.voice.wake import MODELS

HOP, _FFT = 256, 512  # 16 ms steps, 32 ms long
_SLOW = 4  # how many samples become one where only the time matters
_AFTER = 1.2  # seconds after the last sound that was played, in which the room may still hold it
_LATELY = 12  # steps, a fifth of a second, over which it is weighed whether somebody speaks

_Spectrum = np.ndarray[Any, np.dtype[np.complex64]]


# -- what was played --------------------------------------------------------------------------

_TAPS, _PHASES = 24, 64


def _between() -> np.ndarray[Any, np.dtype[np.float32]]:
    """Weights that read a sound between its samples, for 65 places from one sample to the next."""
    here = np.arange(_TAPS) - _TAPS // 2 + 1 - np.arange(_PHASES + 1)[:, None] / _PHASES
    rows = np.sinc(here) * np.cos(np.pi * here / (_TAPS + 2)) ** 2
    return np.asarray((rows / rows.sum(axis=1, keepdims=True))[:, ::-1], np.float32)


_BETWEEN = _between()
_SMOOTH = np.asarray(np.hanning(18)[1:-1] / np.hanning(18).sum(), np.float32)


class Played:
    """The last four seconds that went to the loudspeaker, by the number of the sample."""

    LONG = 1 << 16

    def __init__(self) -> None:
        self._kept = np.zeros(self.LONG + _TAPS, np.float32)
        self._slow = np.zeros(self.LONG // _SLOW, np.float32)
        self.end = 0
        """The number of the sample that comes next."""

    def add(self, sound: Wave) -> None:
        if not len(sound):
            return
        last = self.end // _SLOW
        self._kept = np.concatenate([self._kept[len(sound) :], sound])[-self.LONG - _TAPS :]
        self.end += len(sound)
        if more := self.end // _SLOW - last:
            # Where only the time matters, one sample of four is enough. The numbers stay the same, divided by four.
            more = min(more, len(self._slow))
            tail = self._kept[len(self._kept) - (self.end % _SLOW) - more * _SLOW - len(_SMOOTH) + _SLOW :]
            slow = np.convolve(tail, _SMOOTH, "valid")[::_SLOW][:more]
            self._slow = np.concatenate([self._slow[more:], slow])

    def read(self, at: float, count: int) -> Wave:
        """`count` samples from the place `at`, which may lie between two of them. What is not there is silence."""
        whole = int(np.floor(at))
        begin = whole - _TAPS // 2 + 1 - (self.end - len(self._kept))
        piece = _cut(self._kept, begin, begin + count + _TAPS - 1)
        return np.asarray(np.convolve(piece, _BETWEEN[round((at - whole) * _PHASES)], "valid"), np.float32)

    def slow(self, end: float, count: int) -> Wave:
        """`count` of the slow samples up to the place `end`."""
        stop = int(end) // _SLOW - (self.end // _SLOW - len(self._slow))
        return _cut(self._slow, stop - count, stop)


def _cut(sound: Wave, begin: int, stop: int) -> Wave:
    if begin >= 0 and stop <= len(sound):
        return sound[begin:stop]
    piece = np.zeros(stop - begin, np.float32)
    first, last = max(0, begin), min(len(sound), stop)
    if last > first:
        piece[first - begin : last - begin] = sound[first:last]
    return piece


# -- how late it comes back -------------------------------------------------------------------


class Lateness:
    """Compares the last half second of the microphone with what was played up to 0.8 s before it."""

    _NEAR, MOST, _SIZE = 2048, 3200, 8192
    _KEEP = 0.75

    def __init__(self) -> None:
        hertz = np.arange(self._SIZE // 2 + 1) * RATE / _SLOW / self._SIZE
        self._band = ((hertz > 250) & (hertz < 1900)).astype(np.float32)
        self._near = np.zeros(self._NEAR, np.float32)
        self.forget()

    def forget(self) -> None:
        self._sum: _Spectrum = np.zeros(self._SIZE // 2 + 1, np.complex64)

    def hear(self, near: Wave) -> None:
        slow = np.convolve(near, _SMOOTH, "same")[::_SLOW]
        self._near = np.concatenate([self._near[len(slow) :], slow])

    def look(self, played: Played, now: float) -> tuple[int, float] | None:
        """How many samples ago what is heard now was played, and how far that stands out from every other answer.
        `now` is the place in what was played that belongs to the end of what was heard."""
        far = played.slow(now, self._NEAR + self.MOST)
        if float(far @ far) < 1e-7 * len(far):
            return None
        cross = np.fft.rfft(self._near, self._SIZE) * np.conj(np.fft.rfft(far, self._SIZE))
        weight = np.abs(cross)
        cross *= self._band / (weight + 1e-9 * float(weight.max()) + 1e-12)
        self._sum = np.asarray(self._KEEP * self._sum + (1 - self._KEEP) * cross, np.complex64)
        like = np.abs(np.fft.irfft(self._sum))
        # The microphone's piece ends where the played one does, so being on time is a turn by the difference in length.
        like = like[(np.arange(self.MOST) - self.MOST) % self._SIZE]
        best = int(np.argmax(like))
        return best * _SLOW, float(like[best] / (np.median(like) + 1e-12))


# -- the way through the room -----------------------------------------------------------------

# Every third pitch is enough to see that the clocks run apart.
_THIRD = slice(1, None, 3)
_BINS = np.arange(HOP + 1, dtype=np.float32)[_THIRD]


class Filter:
    """What the loudspeaker, the room and the microphone do to a sound, learned while it is played.

    A Kalman filter in the frequency domain, in ten pieces of 16 ms. How much it learns from a moment follows from
    how well it knows each pitch already and from how much there is that it cannot explain. So it goes on while a
    person speaks, and does not take the person for a change of the room.
    """

    PARTS = 10
    _STAYS, _START, _SHARE, _SMOOTHED = 0.999**2, 0.02, 0.3, 0.6

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        shape = (self.PARTS, HOP + 1)
        self._far: _Spectrum = np.zeros(shape, np.complex64)
        self.way: _Spectrum = np.zeros(shape, np.complex64)
        self._last = np.zeros(HOP, np.float32)
        self._rest = np.full(HOP + 1, 1e-3, np.float32)
        self._doubt = np.full(shape, self._START, np.float32)
        self._turn = 0
        self.keep()

    def doubt(self) -> None:
        """Something has changed: learn quickly again, from what is known already."""
        np.maximum(self._doubt, self._START, out=self._doubt)

    def keep(self) -> None:
        """What is known now is right."""
        self._known = self.way.copy(), self._rest.copy(), self._doubt.copy()

    def back(self, far: Wave) -> Wave:
        """What comes back of a sound by the way that was right. The first `PARTS` steps of it only ring in the rest."""
        spectra, steps = _in_steps(far), len(far) // HOP - self.PARTS
        there = self.PARTS - 1 + np.arange(steps)[:, None] - np.arange(self.PARTS)
        return np.asarray(np.fft.irfft((self._known[0] * spectra[there]).sum(axis=1))[:, HOP:], np.float32).reshape(-1)

    def again(self, far: Wave) -> None:
        """Go on from what was right. It was another part of what was played that came along the way: the last `PARTS + 1`
        steps of it."""
        way, rest, doubt = self._known
        self.way, self._rest, self._doubt = way.copy(), rest.copy(), doubt.copy()
        self._far = _in_steps(far)[::-1].copy()
        self._last = far[-HOP:].copy()

    def step(self, far: Wave, near: Wave) -> tuple[Wave, Wave, float]:
        """What is left of `near`, what was taken away, and how many samples the two clocks ran apart in this step."""
        latest = np.fft.rfft(np.concatenate([self._last, far]))
        self._last = far
        self._far[1:] = self._far[:-1].copy()
        self._far[0] = latest
        own = np.fft.irfft((self.way * self._far).sum(axis=0))[HOP:].astype(np.float32)
        left = near - own
        error = np.fft.rfft(np.concatenate([np.zeros(HOP, np.float32), left]))
        self._rest = self._SMOOTHED * self._rest + (1 - self._SMOOTHED) * _power(error)
        loud = _power(self._far)
        gain = self._doubt / (0.5 * (self._doubt * loud).sum(axis=0) + self._SHARE * self._rest + 1e-6)
        change = gain * np.conj(self._far) * error
        known, turned = _power(self.way), 0.0
        self._turn = (self._turn + 1) % 4
        if self._turn % 2:
            # A way through the room has no samples from before it began. That is put right for half of it at a time.
            some = slice(self._turn // 2, None, 2)
            kept = np.fft.irfft(self.way[some] + change[some])
            kept[:, HOP:] = 0
            change[some] = np.fft.rfft(kept) - self.way[some]
        elif float(far @ far) > 1e-6 * HOP:
            was, by = self.way[:, _THIRD], change[:, _THIRD]
            firm = float((known[:, _THIRD] * _BINS * _BINS).sum()) * 2 * np.pi / _FFT
            turned = 2 * float(((by.imag * was.real - by.real * was.imag) * _BINS).sum()) / max(firm, 1e-3)
        self.way += change
        self._doubt *= self._STAYS * np.maximum(1 - 0.5 * gain * loud, 0)
        self._doubt += (1 - self._STAYS) * known + 1e-9
        return left, own, turned


def _in_steps(sound: Wave) -> _Spectrum:
    """The spectrum of each step of a sound together with the one before it. The first has none before it."""
    steps = sound.reshape(-1, HOP)
    return np.fft.rfft(np.concatenate([steps[:-1], steps[1:]], axis=1)).astype(np.complex64)


def _power(spectrum: Any) -> Any:
    return spectrum.real**2 + spectrum.imag**2


# -- its own voice, or somebody else's --------------------------------------------------------


def _bands(count: int = 28, low: float = 100.0, high: float = 7600.0) -> np.ndarray[Any, np.dtype[np.float32]]:
    """`(257, bands)`: overlapping bands, as wide as the ear hears them. In each place they come to one."""
    ear = np.linspace(21.4 * np.log10(1 + low / 229), 21.4 * np.log10(1 + high / 229), count)
    middles = 229 * (10 ** (ear / 21.4) - 1) / (RATE / _FFT)
    middles = np.maximum(middles, 3 + np.arange(count) * 1.0)
    places = np.arange(HOP + 1)
    return np.stack([np.interp(places, middles, row) for row in np.eye(count)], axis=1).astype(np.float32)


BANDS = _bands()
SHAPE = np.sqrt(np.hanning(_FFT + 1)[:-1]).astype(np.float32)


def looks(left: Wave, own: Wave, played: Wave) -> tuple[_Spectrum, Wave]:
    """The spectra of what is left, and what `Apart` goes by: how loud each band is in what is left, in what was taken
    away and in what was played. Each of the three is `(n, 512)`, and the numbers are `(n, 84)`."""
    spectra = np.fft.rfft(np.stack([left, own, played]) * SHAPE).astype(np.complex64)
    loud = np.log10(_power(spectra) @ BANDS + 1e-6).astype(np.float32)
    return spectra[0], np.concatenate([loud[0], loud[1], loud[2]], axis=-1)


class Apart:
    """Tells what somebody else says from what is left of the voice of NEXUS, band by band, every 16 ms.

    A small network that remembers what it heard: how much is left of a voice differs from one loudspeaker to the next.
    """

    def __init__(self, file: Path) -> None:
        with np.load(file) as store:
            self._parts = {name: np.asarray(store[name], np.float32) for name in store.files}
        self.forget()

    def forget(self) -> None:
        self._kept = np.zeros(self._parts["keep_b"].shape, np.float32)
        self.keep()

    def keep(self) -> None:
        """What it heard up to now was what it seemed to be."""
        self._calm = self._kept

    def again(self) -> None:
        """What it heard since then was not."""
        self._kept = self._calm

    def hear(self, seen: Wave) -> tuple[Wave, Wave]:
        """Rows of `looks`, one after the other. For each, how much of each band is somebody else, and how likely it is
        that they speak."""
        part, both = self._parts, []
        for value in np.maximum(((seen - part["mean"]) / part["scale"]) @ part["in_w"] + part["in_b"], 0):
            known = np.concatenate([value, self._kept])
            keep = _chance(known @ part["keep_w"] + part["keep_b"])
            use = _chance(known @ part["use_w"] + part["use_b"])
            fresh = np.tanh(np.concatenate([value, use * self._kept]) @ part["new_w"] + part["new_b"])
            self._kept = np.asarray(keep * self._kept + (1 - keep) * fresh, np.float32)
            both.append(np.concatenate([value, self._kept]))
        told = _chance(np.stack(both) @ part["out_w"] + part["out_b"])
        return told[:, 1:], told[:, 0]


def _chance(value: Any) -> Any:
    return 1 / (1 + np.exp(-np.clip(value, -30, 30)))


# -- all of it --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Left:
    """A block of the microphone, without the voice of NEXUS."""

    sound: Pcm
    other: float = 0.0
    """How likely it is that somebody else speaks, from 0 to 1. Known only while the room holds the voice of NEXUS."""


class Echo:
    """Give it every block of the microphone together with what went to the loudspeaker since the last one."""

    _MARGIN = 96  # samples of the filter before the sound comes back: what is known of the time is not exact
    # How far a time has to stand out before it is believed. A short piece of any two sounds looks alike somewhere, so
    # it is more in the first moments. Without an echo, with headphones, it stays below that.
    _SURE, _AT_FIRST, _FIRST, _FEWEST = 22.0, 60.0, 10, 4
    _OFTEN = 24  # looks, one after the other: before all of an echo has come back, a wrong time can stand out too
    _FOLLOWS, _MOST_APART = 0.01, 5e-4  # how fast it follows the other clock, and how far two clocks run apart at most
    _GUESS = 2400  # samples: how late an echo is, before anything is known
    # Until it is known how late an echo comes back, nobody can say whose voice it is. With headphones none ever comes.
    _NOBODY_KNOWS = RATE
    # Samples the filter needs after the time was found, before what it leaves says anything about who speaks.
    _SETTLES = RATE // 2
    _WAITS = RATE // 2  # samples in which nothing at all is played, before the line counts as closed
    # How much of a block may be left before it is asked whether its voice only comes at another time, how much of the block
    # the way that is known has to explain then (a wrong time explains less than a quarter), and how much more may be left
    # than was heard, before it is clear that something was taken away that is not there.
    _LOST, _EXPLAINS, _PHANTOM = 0.35, 0.35, 1.2

    def __init__(self, folder: Path = MODELS) -> None:
        self._folder = folder
        self._played, self._late, self._filter = Played(), Lateness(), Filter()
        # The place in what was played that belongs to the next sample of the microphone, by the time both arrived, and
        # the place the filter reads, which is as much earlier as the echo is late.
        self._now = self._at = self._apart = 0.0
        self._late_by: int | None = None
        self._guess = self._GUESS
        self._seen: list[int | None] = []
        self._looked = 0
        self._heard = self._left = 1e-9
        self._loudest = 1e-9  # lately
        # Of the latest block: whether the filter explains it, whether its voice came at another time from there on, and
        # whether something was taken away that is not there. And how the clocks ran when it last explained one.
        self._explains = self._again = self._phantom = False
        self._ran = 0.0
        self._open, self._silent = False, RATE * 60
        self._none = 0  # samples of the microphone since something was played last, or silence
        self._new = 0  # samples of the microphone since the loudspeaker was opened anew
        self._found_at = 0  # and how many of them had come when the time of the echo was found
        self._before = np.zeros((3, HOP), np.float32)
        self._half = np.zeros(HOP, np.float32)
        self._chances = np.zeros(_LATELY - 1)

    @cached_property
    def _tells(self) -> Apart:
        return Apart(self._folder / "apart.npz")

    @property
    def at_work(self) -> bool:
        """Whether the room may hold the voice of NEXUS right now."""
        return self._silent < _AFTER * RATE

    def clean(self, block: Pcm, far: Wave) -> Left:
        """`far` is what the loudspeaker was given since the last block. Without it this costs nothing."""
        if not self.keep_time(len(block), far):
            return Left(block)
        near = np.asarray(block / 32768, np.float32)
        spectra, seen = self.look(near)
        if self._again:
            # What was made of the moments before was made of a voice at the wrong time.
            self._tells.again()
            self._chances[:] = 0
        shares, chances = self._tells.hear(seen)
        if self._explains:
            self._tells.keep()
        elif self._again or self._phantom:
            self._tells.again()
            chances = np.zeros_like(chances)
        halves = np.fft.irfft(spectra * (shares @ BANDS.T)).astype(np.float32) * SHAPE
        sound = halves[:, :HOP] + np.concatenate([self._half[None], halves[:-1, HOP:]])
        self._half = halves[-1, HOP:]
        whole = np.clip(np.round(sound.reshape(-1) * 32768), -32768, 32767).astype(np.int16)
        # One moment is no voice. What counts is the last fifth of a second, wherever a block happens to end.
        self._chances = np.concatenate([self._chances, chances])
        lately = np.convolve(self._chances, np.ones(_LATELY) / _LATELY, "valid")
        self._chances = self._chances[len(chances) :]
        # In the first moments after the time was found the filter has taken little away yet, and its own voice is what
        # is left. On a real Windows NEXUS stopped for it in nine answers of thirty.
        settled = self._late_by is not None and self._new - self._found_at > self._SETTLES
        known = settled or (self._late_by is None and self._new > self._NOBODY_KNOWS)
        return Left(whole, float(lately.max()) if known else 0.0)

    # -- the time -----------------------------------------------------------------------------

    def keep_time(self, count: int, far: Wave) -> bool:
        """`count` samples of the microphone came with what was played meanwhile. Returns whether there is work."""
        self._none = 0 if len(far) else self._none + count
        if self._none:
            # The line was closed. Or the sound card waits for its next piece, and goes on with it in a moment.
            self._open = self._open and self._none < self._WAITS
            if not self.at_work:
                return False
            far = np.zeros(count, np.float32)
        elif not self._open:
            # The loudspeaker was opened anew. How late it is now is not known, only how late it was the last time.
            self._open, self._late_by, self._seen, self._looked, self._new = True, None, [], 0, 0
            self._late.forget()
        working = self.at_work
        self._new += count
        self._played.add(far)
        self._silent = 0 if float(np.abs(far).max()) > 1e-4 else self._silent + count
        off = self._played.end - (self._now + count)
        # The two sound cards hand over their pieces unevenly. Only what stays off for long is a change.
        self._now = self._now + 0.004 * off if abs(off) < RATE // 5 else float(self._played.end - count)
        if self.at_work and not working:
            self._tells.forget()
            self._before[:] = self._half[:] = 0
            self._chances[:] = 0
        if not self.at_work:
            # Nothing is said, but the line stays open: the time goes on, and what is known of it stays true.
            self._now += count * (1 + self._apart)
            self._at += count * (1 + self._apart)
        return self.at_work

    def _find(self, count: int) -> None:
        """Look for how late the echo is: at every block in the first two seconds and until it is known, and twice a second
        or less after that."""
        if self._late_by is not None and self._looked > self._OFTEN and self._looked % 8:
            self._looked += 1
            return
        found = self._late.look(self._played, self._now + count)
        if found is None:
            return
        self._looked += 1
        late, sure = found
        needed = self._SURE + self._AT_FIRST * max(0.0, 1 - self._looked / self._FIRST)
        self._seen = [*self._seen[-2:], late if self._looked >= self._FEWEST and sure > needed else None]
        known = [one for one in self._seen if one is not None]
        if len(known) < 2 or max(known) - min(known) > 24 or self._seen[-1] is None:
            return
        here = self._now - self._at + self._MARGIN
        if self._late_by is None or (abs(late - here) > 64 and self._left > 0.4 * self._heard):
            self._found_at = self._new if self._late_by is None else self._found_at
            self._late_by = self._guess = late
            self._at = self._now - late + self._MARGIN
            self._filter.doubt()
            self._chances[:] = 0  # whose voice it was could not be told before

    # -- the sound ----------------------------------------------------------------------------

    def look(self, near: Wave) -> tuple[_Spectrum, Wave]:
        """Take away what the filter knows, and what `Apart` goes by for the rest: one row for every 16 ms."""
        frames = []
        for index, hops in enumerate(self._take_away(near)):
            frames.append(np.concatenate([np.concatenate([self._before[index][None], hops[:-1]]), hops], axis=1))
            self._before[index] = hops[-1]
        return looks(*frames)

    def _take_away(self, near: Wave) -> tuple[Wave, Wave, Wave]:
        """What is left of a block, what was taken out of it, and what was played, each as `(hops, 256)`."""
        count, hops = len(near), near.reshape(-1, HOP)
        heard = float((near**2).mean())
        self._loudest = max(0.995 * self._loudest, heard)
        self._late.hear(near)
        self._find(count)
        self._explains = self._again = self._phantom = False
        if self._late_by is None:
            at = self._now - self._guess + self._MARGIN
            left, own, played = hops, np.zeros_like(hops), self._played.read(at, count).reshape(-1, HOP)
        else:
            left, own, played = self._filtered(hops)
            # In a pause there is nothing to find.
            lost = heard > 1e-3 * self._loudest and float((left**2).mean()) > self._LOST * heard
            self._again = lost and self._comes_later(near)
            if self._again:
                left, own, played = self._filtered(hops)
            rest = float((left**2).mean())
            self._explains, self._phantom = rest <= self._LOST * heard, rest > self._PHANTOM * heard
            if self._explains:
                self._filter.keep()
                self._ran = self._apart
            elif self._phantom:
                left, own = hops, np.zeros_like(hops)
        self._now += count * (1 + self._apart)
        self._heard = 0.7 * self._heard + 0.3 * heard
        self._left = 0.7 * self._left + 0.3 * float((left**2).mean())
        return left, own, played

    def _filtered(self, hops: Wave) -> tuple[Wave, Wave, Wave]:
        left, own, played = np.zeros((3, *hops.shape), np.float32)
        for index, hop in enumerate(hops):
            played[index] = self._played.read(self._at, HOP)
            self._at += HOP * (1 + self._apart)
            left[index], own[index], turned = self._filter.step(played[index], hop)
            self._apart = float(
                np.clip(self._apart + self._FOLLOWS * turned / HOP, -self._MOST_APART, self._MOST_APART)
            )
        return left, own, played

    def _comes_later(self, near: Wave) -> bool:
        """A block is not what was expected. Either somebody speaks, or the sound card had to wait for its next piece, as
        it does on a busy computer, and everything comes later from then on. NEXUS took its own voice for somebody
        else's then, for two seconds, and stopped. The way through the room is still the same: if it explains this block at
        another time, that is the time, and the filter goes back to where the block began."""
        count, rings = len(near), Filter.PARTS * HOP
        begin = self._at - count * (1 + self._apart)
        # In whole steps, how much sooner than expected it may come, which is not before it was played, and how much later.
        since = int(self._played.end - begin) - count
        sooner, later = (max(0, far) // HOP * HOP for far in (since, Lateness.MOST * _SLOW - since))
        own = self._filter.back(self._played.read(begin - later - rings, rings + later + count + sooner))
        size = 1 << int(np.ceil(np.log2(len(own))))
        same = np.fft.irfft(np.fft.rfft(own, size) * np.conj(np.fft.rfft(near, size)), size)[: later + sooner]
        until = np.cumsum(np.concatenate([[0.0], own.astype(np.float64) ** 2]))
        loud = (until[count:] - until[:-count])[: later + sooner]
        explained = np.maximum(same, 0) ** 2 / (loud + 1e-3 * loud.max() + 1e-9) / (float(near @ near) + 1e-9)
        best = int(np.argmax(explained))
        if explained[best] < self._EXPLAINS or abs(best - later) < 16:
            return False
        self._now, self._at, self._apart = float(self._played.end - count), begin + best - later, self._ran
        self._late_by = self._guess = int(self._now - self._at + self._MARGIN)
        self._filter.again(self._played.read(self._at - rings - HOP, rings + HOP))
        self._late.forget()
        self._seen = []
        return True
