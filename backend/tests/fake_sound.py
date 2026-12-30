"""A room for the tests: what is played into it reaches the microphone, and nothing is really heard."""

import asyncio
import threading
from collections.abc import Callable
from typing import Any

import numpy as np

from nexus.infrastructure.sound import BLOCK, RATE, SoundError
from nexus.voice.echo import Left


class FakeMicrophone:
    def __init__(self) -> None:
        self.hear: Callable[[Any], None] | None = None
        self.lost: Callable[[], None] | None = None
        self.opened = 0
        self.missing = False
        # Whether it can be heard without the cleaning of the computer, and who listens to that.
        self.plain = False
        self.uncleaned: Callable[[Any], None] | None = None

    def devices(self) -> list[str]:
        return ["Desk microphone"]

    def open(
        self,
        device: str,
        hear: Callable[[Any], None],
        lost: Callable[[], None],
        plain: Callable[[Any], None] | None = None,
    ) -> bool:
        if self.missing:
            raise SoundError("No microphone is connected.")
        self.hear, self.lost, self.uncleaned = hear, lost, plain if self.plain else None
        self.opened += 1
        return self.uncleaned is not None

    def close(self) -> None:
        self.hear = self.uncleaned = None

    async def say(self, sound: np.ndarray, pace: float = 0.0) -> None:
        """Block by block, as a sound card delivers it. `pace` is the real time between two blocks."""
        padded = np.concatenate([sound, np.zeros(-len(sound) % BLOCK, np.int16)]).astype(np.int16)
        for at in range(0, len(padded), BLOCK):
            if self.hear:
                self.hear(padded[at : at + BLOCK])
            await asyncio.sleep(pace)

    async def silence(self, seconds: float, pace: float = 0.0) -> None:
        await self.say(np.random.default_rng(1).normal(0, 6, int(seconds * RATE)).astype(np.int16), pace)


class FakeLoudspeaker:
    """Plays at once, or takes as long as told, so an interruption can arrive in between."""

    def __init__(self) -> None:
        self.played: list[tuple[int, float]] = []
        self.stopped = 0
        self.takes: float | None = 0.0
        self._timer: threading.Timer | None = None
        self._done: Callable[[], None] | None = None
        # What follows what plays now, and how many sounds followed another without a gap.
        self._waits: list[tuple[np.ndarray, int, float, Callable[[], None]]] = []
        self.followed = 0

    @property
    def playing(self) -> bool:
        return self._timer is not None and self._timer.is_alive()

    def play(self, sound: np.ndarray, rate: int, volume: float, done: Callable[[], None]) -> None:
        self._quit()
        self._begin(sound, rate, volume, done)

    def _begin(self, sound: np.ndarray, rate: int, volume: float, done: Callable[[], None]) -> None:
        def over() -> None:
            waits = self._waits.pop(0) if self._waits else None
            if waits:
                self._begin(*waits)
            else:
                self._timer = None
            done()

        self.played.append((len(sound), len(sound) / rate))
        self._done = done
        self._timer = threading.Timer(len(sound) / rate if self.takes is None else self.takes, over)
        self._timer.daemon = True
        self._timer.start()

    def follow(self, sound: np.ndarray, rate: int, volume: float, done: Callable[[], None]) -> None:
        if not self.playing:
            return self.play(sound, rate, volume, done)
        self.followed += 1
        self._waits.append((sound, rate, volume, done))

    def _quit(self) -> None:
        playing, self._timer = self.playing and self._timer, None
        waits, self._waits = self._waits, []
        if playing and self._done:
            playing.cancel()
            self._done()
        for *_, done in waits:
            done()

    def stop(self) -> None:
        self.stopped += 1
        self._quit()

    def skip(self) -> None:
        """What plays now has been said."""
        self._quit()

    def sent(self) -> np.ndarray:
        """Nothing of it goes through the air here. `FakeEcho` says who speaks."""
        return np.zeros(0, np.float32)


class FakeEcho:
    """Knows from the loudness of a block who speaks while NEXUS does: `own` is its own voice, and nothing is left of
    it. Everything as loud as something else is somebody else, and silence is nobody."""

    def __init__(self, loudspeaker: FakeLoudspeaker, own: int) -> None:
        self._loudspeaker, self._own = loudspeaker, own
        self.still = False  # a test says that the room has been quiet for a while, though NEXUS is not done yet
        self.rings = False  # and that the room goes on ringing after it stopped

    @property
    def at_work(self) -> bool:
        return (self._loudspeaker.playing or self.rings) and not self.still

    def clean(self, block: np.ndarray, far: np.ndarray) -> Left:
        loud = int(np.abs(block).max())
        return Left(block, 0.0 if loud in {0, self._own} or not self.at_work else 1.0)
