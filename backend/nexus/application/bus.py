"""Events inside the service. Every subscriber has its own bounded queue."""

import asyncio
import itertools
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from pydantic import BaseModel


class Event(BaseModel):
    seq: int
    type: str
    data: Any


class Bus:
    def __init__(self, capacity: int = 512) -> None:
        self._capacity = capacity
        self._numbers = itertools.count(1)
        self._queues: set[asyncio.Queue[Event]] = set()
        self._watching: set[asyncio.Queue[Event]] = set()

    @property
    def watchers(self) -> int:
        """Listeners that show what they receive to a person: a window, a phone, a terminal."""
        return len(self._watching)

    def publish(self, type: str, data: BaseModel | dict[str, Any] | None = None) -> None:
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else (data or {})
        event = Event(seq=next(self._numbers), type=type, data=payload)
        for queue in tuple(self._queues):
            if queue.full():
                # A stalled window loses the oldest event. It reloads when it sees the gap in `seq`.
                queue.get_nowait()
            queue.put_nowait(event)

    @asynccontextmanager
    async def subscribe(self, watching: bool = False) -> AsyncIterator[asyncio.Queue[Event]]:
        """`watching` is for a listener that shows the events to a person. The others are parts of NEXUS itself."""
        queue: asyncio.Queue[Event] = asyncio.Queue(self._capacity)
        self._queues.add(queue)
        if watching:
            self._watching.add(queue)
        try:
            yield queue
        finally:
            self._queues.discard(queue)
            self._watching.discard(queue)
