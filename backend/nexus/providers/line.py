"""The line to a service on the internet: open before somebody needs it, and tried again when it breaks.

On a weak line a connection is lost now and then. NEXUS took the first one for the end, left the service alone for a minute
and said so aloud. Before the first word of an answer has come nothing was said and nothing done, so until then the same
request may be sent again.
"""

import asyncio
import logging
import sys
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import httpx

from nexus.providers.base import Call, ModelError

log = logging.getLogger(__name__)
# Seconds within which a connection has to stand, and within which a service has to begin its answer. On a good line
# both together take one.
CONNECT, BEGINS = 6.0, 20.0
# How long a line stays open when nothing goes over it. The next question of a conversation comes sooner. One that has
# been still for longer may be dead without anybody having said so.
_STAYS = 50.0
# The pauses before the same request is sent again, and the seconds after which it is not any more.
PAUSES = (0.3, 1.0, 2.5)
_ENOUGH = 40.0
# “Try again in twenty seconds” is too long for somebody who waits for a word.
_SOON = 5.0


def client(silence: float, headers: dict[str, str] | None = None, trust_env: bool = True) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(silence, connect=CONNECT),
        limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=_STAYS),
        headers=headers,
        trust_env=trust_env,
    )


class Seen:
    """What the line was like lately: how long a journey there and back takes, and how many answers were lost on it. It is
    known from what NEXUS does anyway. Nothing is sent to find it out."""

    _HOUR = 3600.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._journeys: deque[float] = deque(maxlen=9)
        self._lost: deque[float] = deque(maxlen=99)
        self._left = 0.0

    async def follow(self, request: httpx.Request) -> None:
        request.extensions = {**request.extensions, "trace": self._trace}

    async def _trace(self, event: str, facts: dict[str, Any]) -> None:
        # A connection stands after one journey there and back. The rest of what opens it is reckoning on both sides.
        if event == "connection.connect_tcp.started":
            self._left = self._clock()
        elif event == "connection.connect_tcp.complete":
            self._journeys.append(1000 * (self._clock() - self._left))

    def was_lost(self) -> None:
        self._lost.append(self._clock())

    @property
    def journey_ms(self) -> int | None:
        """The middle one of the last journeys. A single slow one says nothing about the line."""
        return round(sorted(self._journeys)[len(self._journeys) // 2]) if self._journeys else None

    @property
    def lost(self) -> int:
        """How many answers had to be asked for once more, or never came, in the last hour."""
        return sum(self._clock() - at < self._HOUR for at in self._lost)


class Line:
    """The way to one service. It takes three journeys there and back to open, which on a weak line is half a second."""

    def __init__(self, client: httpx.AsyncClient, address: str) -> None:
        self._client, self._address, self._used = client, address, float("-inf")
        self.seen = Seen()
        client.event_hooks["request"].append(self.seen.follow)

    def used(self) -> None:
        self._used = time.monotonic()

    async def open(self, anew: bool = False) -> bool:
        """Whether the service can be reached. The question is empty: no key is in it, and no word of the user's."""
        if not anew and time.monotonic() - self._used < _STAYS - 10:
            return True
        asked = self._client.build_request("HEAD", self._address, timeout=CONNECT)
        asked.headers.pop("authorization", None)
        try:
            await self._client.send(asked)
        except httpx.HTTPError:
            return False
        self.used()
        return True


@asynccontextmanager
async def begun(asked: AbstractAsyncContextManager[httpx.Response]) -> AsyncIterator[httpx.Response]:
    """An answer that has to begin in time. How long it may be silent later is another matter."""
    try:
        async with asyncio.timeout(BEGINS):
            answer = await asked.__aenter__()
    except TimeoutError as error:
        raise httpx.ReadTimeout("The answer did not begin.") from error
    try:
        yield answer
    except BaseException:
        if not await asked.__aexit__(*sys.exc_info()):
            raise
    else:
        await asked.__aexit__(None, None, None)


async def insisted(
    ask: Callable[[], AsyncIterator[str | Call]], lost: Callable[[], None] = lambda: None
) -> AsyncIterator[str | Call]:
    """The answer to a request that is sent again when it was lost, or when the service is busy for a moment. `lost` is told
    of each one that was."""
    began = time.monotonic()
    for pause in (*PAUSES, None):
        silent = True
        try:
            async for piece in ask():
                silent = False
                yield piece
            return
        except ModelError as error:
            if error.why == "offline":
                lost()
            wait = error.wait if error.wait is not None else pause
            if (
                not silent
                or pause is None
                or wait is None
                or wait > _SOON
                or error.why not in {"offline", "busy"}
                or time.monotonic() - began > _ENOUGH
            ):
                raise
            log.info("Asked again after %.1f s: %s", wait, error)
        await asyncio.sleep(wait)
