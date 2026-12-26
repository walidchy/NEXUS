"""Who may come in at all. Decided when a connection arrives, before a single byte of it is read.

The server that answers phones listens on this computer only (127.0.0.1). The gate is what stands on the
network: it accepts a connection, looks at where it comes from, and either closes it at once or passes its
bytes through, untouched and still encrypted, to that server. So a stranger never reaches the code that reads
TLS or HTTP, and turning the door off closes every connection in the same instant.
"""

import asyncio
import contextlib
import logging
import socket
import sys
import time
from collections.abc import Callable

from nexus.security.limits import RateLimiter

log = logging.getLogger(__name__)
_BLOCK = 64 * 1024


class Gate:
    def __init__(
        self,
        allowed: Callable[[str], bool],
        *,
        most: int = 24,
        most_each: int = 8,
        first: float = 10.0,
        quiet: float = 75.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """`first`: seconds a newcomer has to say something. `quiet`: seconds a connection may say nothing."""
        self._allowed, self._most, self._most_each = allowed, most, most_each
        self._first, self._quiet = first, quiet
        self._arrivals = RateLimiter(per_second=5, burst=20, clock=clock)
        self._server: asyncio.Server | None = None
        self._inside: tuple[str, int] = ("127.0.0.1", 0)
        self._open: dict[asyncio.Task[None], str] = {}
        # The port a passed-on connection has on this computer, and the address it really came from.
        self._origins: dict[int, str] = {}
        self.turned_away = 0

    @property
    def connections(self) -> int:
        return len(self._open)

    def came_from(self, port: int) -> str | None:
        """Where the connection that reached the inner server from this port started."""
        return self._origins.get(port)

    async def open(self, address: str, port: int, inside: tuple[str, int]) -> None:
        """Start to listen on one address of this computer. Raises OSError when the port is taken."""
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform == "win32":
                # Nobody else may listen on this port beside NEXUS, not even with the same address.
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((address, port))
        except OSError:
            listener.close()
            raise
        self._inside = inside
        self._server = await asyncio.start_server(self._arrived, sock=listener, backlog=16)

    async def close(self) -> None:
        """Stop listening, and end every connection that is open, now."""
        if self._server is not None:
            self._server.close()
            self._server = None
        waiting = list(self._open)
        for task in waiting:
            task.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)

    def drop(self, address: str) -> None:
        """End every connection from one address."""
        for task, origin in list(self._open.items()):
            if origin == address:
                task.cancel()

    async def _arrived(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        origin = str(peer[0]) if peer else ""
        mine = sum(1 for known in self._open.values() if known == origin)
        if (
            not self._allowed(origin)
            or len(self._open) >= self._most
            or mine >= self._most_each
            or not self._arrivals.allow(origin)
        ):
            self.turned_away += 1
            writer.transport.abort()
            return
        task = asyncio.current_task()
        assert task is not None
        self._open[task] = origin
        try:
            await self._pass(origin, reader, writer)
        except (OSError, asyncio.IncompleteReadError):
            pass
        finally:
            self._open.pop(task, None)
            writer.transport.abort()

    async def _pass(self, origin: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # Somebody who connects and then says nothing holds a place that a phone could have.
        async with asyncio.timeout(self._first):
            opening = await reader.read(_BLOCK)
        if not opening:
            return
        inner_reader, inner_writer = await asyncio.open_connection(*self._inside)
        port = int(inner_writer.get_extra_info("sockname")[1])
        self._origins[port] = origin
        loop, silent = asyncio.get_running_loop(), asyncio.Event()
        timer = [loop.call_later(self._quiet, silent.set)]

        async def carry(source: asyncio.StreamReader, target: asyncio.StreamWriter, first: bytes = b"") -> None:
            block = first or await source.read(_BLOCK)
            while block:
                # Something was said: the silence starts again.
                timer[0].cancel()
                timer[0] = loop.call_later(self._quiet, silent.set)
                target.write(block)
                await target.drain()
                block = await source.read(_BLOCK)

        try:
            ways = [
                asyncio.ensure_future(carry(reader, inner_writer, opening)),
                asyncio.ensure_future(carry(inner_reader, writer)),
                asyncio.ensure_future(silent.wait()),
            ]
            try:
                # Either side closing, or a long silence, ends both directions.
                await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for way in ways:
                    way.cancel()
                await asyncio.gather(*ways, return_exceptions=True)
        finally:
            timer[0].cancel()
            self._origins.pop(port, None)
            inner_writer.transport.abort()
            with contextlib.suppress(OSError, asyncio.CancelledError):
                await inner_writer.wait_closed()
