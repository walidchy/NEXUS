"""A sentence on its way into sound. What there is of it can be heard while the rest is made."""

import asyncio

import numpy as np

Wave = np.ndarray[tuple[int], np.dtype[np.float32]]


class Coming:
    def __init__(self) -> None:
        self.samples: Wave = np.zeros(0, np.float32)
        self.rate = 1
        self.whole = False
        # Set each time there is more of it, or nothing more to come.
        self.changed = asyncio.Event()

    def add(self, samples: Wave, rate: int) -> None:
        self.samples = np.concatenate([self.samples, samples]) if len(self.samples) else samples
        self.rate = rate
        self.changed.set()

    def end(self) -> None:
        self.whole = True
        self.changed.set()

    async def begun(self) -> bool:
        """Waits for the first of it. False when there is none, and never will be."""
        while not len(self.samples) and not self.whole:
            self.changed.clear()
            await self.changed.wait()
        return len(self.samples) > 0
