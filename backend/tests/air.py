"""A room made of numbers that is as hard as a real one.

What the loudspeaker plays comes back into the microphone, and nothing about the way there is told to NEXUS: how late
it is, that the clocks of the two run apart, that the small loudspeaker bends what is loud, and how the room answers.
The rooms are measured ones (`sounds/rooms.txt`). `scripts/wake/echo.py` measures in the same rooms, without the wait.
"""

import asyncio
import time
from collections.abc import Callable
from math import gcd
from pathlib import Path
from typing import Any

import numpy as np

from nexus.infrastructure.sound import BLOCK, RATE, Pcm, Wave, at_16k

with np.load(Path(__file__).parent / "sounds" / "rooms.npz") as _store:
    _MEASURED = {name: _store[name] for name in _store.files}
ROOMS = ("office", "meeting", "kitchen", "lecture")


def response(room: str, place: str) -> Wave:
    """How a room answers a click, from the `laptop` itself or from a `person` at arm's length. As loud as the click."""
    sound = _MEASURED[f"{room}_{place}"].astype(np.float32)
    return sound / float(np.sqrt((sound**2).sum()))


def through(sound: Wave, room: Wave) -> Wave:
    """A sound in a room, with what still rings after it."""
    size = 1 << int(np.ceil(np.log2(len(sound) + len(room))))
    heard = np.fft.irfft(np.fft.rfft(sound, size) * np.fft.rfft(room, size), size)
    return np.asarray(heard[: len(sound) + len(room)], np.float32)


def loudness(sound: Wave) -> float:
    """How loud it is while there is something: the mean of what is less than 30 dB below the loudest moment."""
    rows = sound[: len(sound) // 320 * 320].reshape(-1, 320).astype(np.float64)
    power = (rows**2).mean(axis=1)
    return float(np.sqrt(power[power > power.max() * 1e-3].mean()))


class SmallLoudspeaker:
    """As in a laptop: no bass, a few pitches that ring, and a cone that gives way the further it is pushed."""

    def __init__(self, seed: int, drive: float = 1.0) -> None:
        chance = np.random.default_rng(seed)
        self._drive = drive
        self._bass, self._slow = chance.uniform(180, 380), chance.uniform(250, 500)
        self._rings = [(chance.uniform(600, 5500), chance.uniform(2, 6), chance.uniform(-0.5, 1.2)) for _ in range(4)]
        self._gives, self._leans = chance.uniform(0.25, 0.6), chance.uniform(0.03, 0.12)

    def __call__(self, sound: Wave) -> Wave:
        size = 1 << int(np.ceil(np.log2(len(sound) + RATE // 4)))
        place = 1j * np.fft.rfftfreq(size, 1 / RATE)

        def shaped(what: Any, shape: Any) -> Any:
            return np.fft.irfft(np.fft.rfft(what, size) * shape, size)[: len(sound)]

        pushed = self._drive * sound
        travel = 2 * shaped(pushed, 1 / (1 + place / self._slow))
        bent = pushed * (1 - self._gives * np.clip(travel**2, 0, 1)) + self._leans * travel**2
        bent = np.tanh(1.4 * bent) / 1.4
        low = place / self._bass
        shape = low**2 / (low**2 + np.sqrt(2) * low + 1)
        for pitch, narrow, gain in self._rings:
            shape = shape * (1 + gain * (place * pitch / narrow) / (pitch**2 + place**2 + place * pitch / narrow))
        return np.asarray(shaped(bent, shape), np.float32)


def other_clock(sound: Wave, apart: float) -> Wave:
    """The same sound, played by a clock that is `apart` parts in a million faster than the one it is recorded with."""
    if not apart or len(sound) < 4:
        return sound
    places = np.arange(int(len(sound) / (1 + apart * 1e-6))) * (1 + apart * 1e-6)
    whole = np.clip(places.astype(int), 1, len(sound) - 3)
    part = places - whole
    a, b, c, d = (sound[whole + step].astype(np.float64) for step in (-1, 0, 1, 2))
    return np.asarray(
        b + 0.5 * part * (c - a + part * (2 * a - 5 * b + 4 * c - d + part * (3 * (b - c) + d - a))), np.float32
    )


_HUM = 0.001  # of the microphone itself


class Air:
    """What reaches the microphone: the person, the loudspeaker, both as the room answers them, and a hum."""

    def __init__(self, room: str = "office", seed: int = 5, seconds: int = 600) -> None:
        """There is air for so many seconds."""
        self._person, self._laptop = response(room, "person"), response(room, "laptop")
        self.person, self.played = np.zeros((2, seconds * RATE), np.float32)
        self.at = 0
        self._hum, self._other_hum = np.random.default_rng(seed), np.random.default_rng(seed + 1)

    def add(self, into: Wave, sound: Wave, at: int) -> None:
        into[at : at + len(sound)] += sound[: max(0, len(into) - at)]

    def heard(self, sound: Wave) -> Wave:
        """Something the person says, as it reaches the microphone when nothing else is to be heard."""
        there = through(sound, self._person)
        return np.asarray(there + self._other_hum.normal(0, _HUM, len(there)), np.float32)

    def block(self) -> Pcm:
        mixed = self._answered(self.person, self._person) + self._answered(self.played, self._laptop)
        self.at += BLOCK
        mixed = mixed + self._hum.normal(0, _HUM, BLOCK)
        return np.clip(np.round(mixed * 32768), -32768, 32767).astype(np.int16)

    def _answered(self, sound: Wave, room: Wave) -> Wave:
        past = sound[max(0, self.at - len(room)) : self.at + BLOCK]
        return through(past, room)[len(past) - BLOCK : len(past)] if past.any() else np.zeros(BLOCK, np.float32)


class RoomMicrophone:
    def __init__(self, air: Air) -> None:
        self.air, self.hear = air, None
        self.opened = 0

    def devices(self) -> list[str]:
        return ["The room"]

    def open(self, device: str, hear: Callable[[Pcm], None], lost: Callable[[], None], plain: Any = None) -> bool:
        self.hear, self.opened = hear, self.opened + 1
        return False

    def close(self) -> None:
        self.hear = None

    async def run(self) -> None:
        """One block every 80 ms, as a sound card gives them."""
        loop = asyncio.get_running_loop()
        due = loop.time()
        while True:
            due += BLOCK / RATE
            await asyncio.sleep(max(0.0, due - loop.time()))
            block = self.air.block()
            if self.hear:
                self.hear(block)


class RoomLoudspeaker:
    """Plays into the air. `echo` is how loud it is in its own microphone, `apart` how much faster its clock runs, in
    parts of a million, and `late` how long a sound takes from here into the microphone. NEXUS is told none of them."""

    _HOLDS = 0.06  # seconds of sound that the device has already, when it is told to stop
    _STAYS = 12.0  # seconds without a sound, after which the line is closed. The next one has another delay

    def __init__(
        self,
        air: Air,
        echo: float = 0.5,
        late: float = 0.17,
        apart: float = 60.0,
        seed: int = 5,
        later: Callable[[float, Callable[[], None]], Any] | None = None,
    ) -> None:
        self.air, self.echo, self.late, self.apart = air, echo, late, apart
        # What calls back after so many seconds. Where time does not pass by itself, it is not the loop.
        self._later = later or (lambda seconds, call: asyncio.get_running_loop().call_later(seconds, call))
        self.latency = self._HOLDS
        self.stopped = 0
        self.playing: list[tuple[Any, Callable[[], None]]] = []
        self.seconds = 0.0
        # When each sound began, on the clock of the computer, and how long it is.
        self.began: list[tuple[float, float]] = []
        self._bend = SmallLoudspeaker(seed)
        self._chance = np.random.default_rng(seed)
        # What was handed to the device, on the clock of the device, since the line was opened at `_opened`.
        self._line = np.zeros_like(air.played)
        self._opened = self._told = self._quiet = self._ends = 0
        self._open = False

    def _handed(self) -> int:
        return int((self.air.at - self._opened) * (1 + self.apart * 1e-6)) + int(self._HOLDS * RATE)

    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        self._quit()
        self._put(sound, rate, volume, done, 0)

    def follow(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        self._put(sound, rate, volume, done, self._ends if self.playing else 0)

    def _put(self, sound: Wave, rate: int, volume: float, done: Callable[[], None], after: int) -> None:
        if not self._open:
            self._open, self._opened, self._told = True, self.air.at, 0
            self._line[:] = 0
            self.late += float(self._chance.uniform(-0.015, 0.015))
        step = rate // gcd(rate, RATE)
        ready = at_16k(np.asarray(np.clip(sound * volume, -1, 1), np.float32), rate)
        now = -(-self._handed() // step) * step
        begin = max(now, after)
        self._ends = begin + len(ready)
        self.air.add(self._line, ready, begin)
        heard = other_clock(self._bend(ready), self.apart) * self.echo
        there = self._opened + int(begin / (1 + self.apart * 1e-6)) - int(self._HOLDS * RATE)
        self.air.add(self.air.played, heard, there + int((self._HOLDS + self.late) * RATE))
        self.seconds += len(sound) / rate
        self.began.append((time.monotonic(), len(sound) / rate))
        self._quiet = self.air.at + begin - now + len(ready)

        def finished() -> None:
            # The pieces of one sentence come with the same call, so each is known by its own timer.
            self.playing[:] = [(timer, call) for timer, call in self.playing if timer is not mine[0]]
            done()

        mine = [self._later((begin - now) / RATE + len(sound) / rate + self._HOLDS, finished)]
        self.playing.append((mine[0], done))

    def _quit(self) -> bool:
        playing, self.playing = self.playing, []
        self._line[self._handed() :] = 0
        self.air.played[self.air.at + int((self._HOLDS + self.late) * RATE) :] = 0
        for timer, done in playing:
            timer.cancel()
            done()
        return bool(playing)

    def stop(self) -> None:
        self.stopped += self._quit()

    def sent(self) -> Wave:
        """The device takes its sound in uneven pieces."""
        if self._open and self.air.at - self._quiet > self._STAYS * RATE:
            self._open = False
        if not self._open:
            return np.zeros(0, np.float32)
        upto = max(self._told, self._handed() - int(self._chance.integers(0, 320)))
        told, self._told = self._told, upto
        return self._line[told:upto].copy()
