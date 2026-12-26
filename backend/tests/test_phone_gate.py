"""The gate: real connections on this computer, and what happens to each before a byte of it is read."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

import pytest

from nexus.phone.gate import Gate
from tests.conftest import free_port


class Inner:
    """Stands for the server behind the gate. It says back what it hears, and remembers who came."""

    def __init__(self) -> None:
        self.ports: list[int] = []
        self.server: asyncio.Server | None = None
        self.port = 0

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.ports.append(writer.get_extra_info("peername")[1])
        with contextlib.suppress(OSError):
            while block := await reader.read(1024):
                writer.write(b"heard " + block)
                await writer.drain()
        writer.close()

    async def stop(self) -> None:
        assert self.server is not None
        self.server.close()


@pytest.fixture
async def inner() -> AsyncIterator[Inner]:
    server = Inner()
    await server.start()
    yield server
    await server.stop()


async def opened(inner: Inner, **settings: object) -> tuple[Gate, int]:
    gate = Gate(settings.pop("allowed", lambda address: address == "127.0.0.1"), **settings)  # type: ignore[arg-type]
    port = free_port()
    await gate.open("127.0.0.1", port, ("127.0.0.1", inner.port))
    return gate, port


async def gone(reader: asyncio.StreamReader, within: float = 2.0) -> bool:
    """Whether the other side has ended the connection. One that is only silent has not."""
    try:
        async with asyncio.timeout(within):
            return await reader.read(100) == b""
    except TimeoutError:
        return False
    except OSError:
        return True


async def test_what_a_phone_says_reaches_the_server_and_the_answer_comes_back(inner: Inner) -> None:
    gate, port = await opened(inner)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"hello")
    assert await reader.readexactly(11) == b"heard hello"
    writer.write(b"again")
    assert await reader.readexactly(11) == b"heard again"
    # The server sees a connection from this computer. The gate knows where it really began.
    assert gate.came_from(inner.ports[0]) == "127.0.0.1"
    assert gate.came_from(1) is None
    assert gate.connections == 1
    writer.close()
    await gate.close()
    assert gate.connections == 0 and gate.came_from(inner.ports[0]) is None


async def test_a_stranger_is_closed_at_once_and_never_reaches_the_server(inner: Inner) -> None:
    gate, port = await opened(inner, allowed=lambda address: False)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"GET / HTTP/1.1\r\n\r\n")
    assert await gone(reader)
    assert inner.ports == [] and gate.turned_away == 1 and gate.connections == 0
    await gate.close()


async def test_somebody_who_connects_and_says_nothing_is_dropped(inner: Inner) -> None:
    gate, port = await opened(inner, first=0.2)
    reader, _writer = await asyncio.open_connection("127.0.0.1", port)
    assert await gone(reader)
    assert inner.ports == []  # no place was taken behind the gate
    await gate.close()


async def test_a_long_silence_ends_a_connection(inner: Inner) -> None:
    gate, port = await opened(inner, quiet=0.3)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"hello")
    assert await reader.readexactly(11) == b"heard hello"
    assert await gone(reader)
    assert gate.connections == 0
    await gate.close()


async def test_one_address_cannot_take_every_place(inner: Inner) -> None:
    gate, port = await opened(inner, most_each=2)
    kept = []
    for _ in range(2):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"x")
        assert await reader.readexactly(7) == b"heard x"
        kept.append(writer)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"x")
    assert await gone(reader)
    assert gate.turned_away == 1 and gate.connections == 2
    await gate.close()


async def test_there_are_only_so_many_places(inner: Inner) -> None:
    gate, port = await opened(inner, most=1, most_each=5)
    _, first = await asyncio.open_connection("127.0.0.1", port)
    first.write(b"x")
    await asyncio.sleep(0.05)
    reader, _ = await asyncio.open_connection("127.0.0.1", port)
    assert await gone(reader)
    await gate.close()


async def test_a_flood_of_connections_is_turned_away(inner: Inner) -> None:
    gate, port = await opened(inner, most=100, most_each=100)
    for _ in range(40):
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.close()
    await asyncio.sleep(0.1)
    assert gate.turned_away >= 15  # twenty at once are fine, the rest of a burst is not
    await gate.close()


async def test_closing_the_gate_ends_everything_now_and_frees_the_port(inner: Inner) -> None:
    gate, port = await opened(inner)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"hello")
    assert await reader.readexactly(11) == b"heard hello"
    await gate.close()
    assert await gone(reader)
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_connection("127.0.0.1", port)
    again = Gate(lambda address: True)
    await again.open("127.0.0.1", port, ("127.0.0.1", inner.port))
    await again.close()


async def test_one_address_can_be_dropped_while_the_gate_stays_open(inner: Inner) -> None:
    gate, port = await opened(inner)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"hello")
    assert await reader.readexactly(11) == b"heard hello"
    gate.drop("127.0.0.1")
    assert await gone(reader)
    _, later = await asyncio.open_connection("127.0.0.1", port)
    later.close()
    await gate.close()


async def test_a_port_that_is_taken_says_so(inner: Inner) -> None:
    gate, port = await opened(inner)
    other = Gate(lambda address: True)
    with pytest.raises(OSError, match=r"in use|Only one usage"):
        await other.open("127.0.0.1", port, ("127.0.0.1", inner.port))
    await gate.close()


async def test_a_server_that_is_not_there_ends_the_connection(inner: Inner) -> None:
    gate = Gate(lambda address: True)
    port = free_port()
    await gate.open("127.0.0.1", port, ("127.0.0.1", free_port()))
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"hello")
    # Windows tries a port where nobody listens for two seconds before it gives up.
    assert await gone(reader, within=8)
    assert gate.connections == 0
    await gate.close()
