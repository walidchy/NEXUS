"""Asks a service to identify itself. An open port proves little: something else may hold it."""

import asyncio
import struct
import time
from collections.abc import Awaitable, Callable

import httpx

from nexus.domain.plan import Evidence

HOST = "127.0.0.1"
PORTS = {
    "postgresql": 5432,
    "mysql": 3306,
    "redis": 6379,
    "mongodb": 27017,
    "docker": 0,
    "ollama": 11434,
}


Greeting = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[str | None]]


async def _postgresql(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> str | None:
    # An SSLRequest needs no user or password. Only PostgreSQL answers it with one letter.
    writer.write(struct.pack("!ii", 8, 80877103))
    await writer.drain()
    answer = await reader.readexactly(1)
    return "speaks the PostgreSQL protocol" if answer in {b"S", b"N"} else None


async def _mysql(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> str | None:
    header = await reader.readexactly(5)
    if header[4] not in {10, 255}:
        return None
    if header[4] == 255:
        return "speaks the MySQL protocol"
    version = (await reader.readuntil(b"\0"))[:-1].decode(errors="replace")
    return f"MySQL {version}"[:60]


async def _redis(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> str | None:
    writer.write(b"PING\r\n")
    await writer.drain()
    answer = await reader.readline()
    if answer.startswith(b"+PONG"):
        return "answered PONG"
    return "asks for a password" if answer.startswith(b"-NOAUTH") else None


async def _mongodb(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> str | None:
    # {hello: 1, $db: "admin"} as an OP_MSG.
    document = b"\x10hello\x00\x01\x00\x00\x00\x02$db\x00\x06\x00\x00\x00admin\x00"
    bson = struct.pack("<i", len(document) + 5) + document + b"\x00"
    body = struct.pack("<iB", 0, 0) + bson
    writer.write(struct.pack("<iiii", 16 + len(body), 1, 0, 2013) + body)
    await writer.drain()
    header = await reader.readexactly(16)
    return "speaks the MongoDB protocol" if struct.unpack("<iiii", header)[3] == 2013 else None


_GREETINGS: dict[str, Greeting] = {
    "postgresql": _postgresql,
    "mysql": _mysql,
    "redis": _redis,
    "mongodb": _mongodb,
}


async def probe_service(service: str, label: str, port: int | None = None, limit: float = 2.0) -> Evidence:
    started = time.perf_counter()
    port = port or PORTS[service]
    detail, ok, connected = "", False, False
    try:
        async with asyncio.timeout(limit):
            if service == "ollama":
                detail, ok = await _http_identity(f"http://{HOST}:{port}/api/version", "version")
            elif service == "docker":
                detail, ok = await _docker()
            else:
                reader, writer = await asyncio.open_connection(HOST, port)
                connected = True
                try:
                    known = await _GREETINGS[service](reader, writer)
                finally:
                    writer.close()
                ok = known is not None
                detail = known or "Something else is using this port"
    except TimeoutError:
        # Windows keeps knocking on a closed port for two seconds before it gives up.
        detail = "No answer in time" if connected else "Nothing is listening"
    except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, httpx.HTTPError):
        detail = "Nothing is listening" if service != "docker" else "The Docker engine is not running"
    where = f" on port {port}" if port else ""
    return Evidence(
        ok=ok,
        label=f"{label} answers{where}" if ok else f"{label} does not answer{where}",
        detail=detail,
        took_ms=round((time.perf_counter() - started) * 1000, 1),
    )


async def _http_identity(address: str, field: str) -> tuple[str, bool]:
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
        answer = (await client.get(address)).raise_for_status().json()
    return f"{field} {answer[field]}", True


async def _docker() -> tuple[str, bool]:
    process = await asyncio.create_subprocess_exec(
        "docker",
        "version",
        "--format",
        "{{.Server.Version}}",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    output, _ = await process.communicate()
    version = output.decode().strip()
    return (
        (f"engine {version}", True)
        if process.returncode == 0 and version
        else ("The Docker engine is not running", False)
    )


async def probe_address(address: str, limit: float = 3.0) -> Evidence:
    """Any HTTP answer below 500 means a server is there. A sign-in page is a fine answer."""
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=limit, trust_env=False) as client:
            answer = await client.get(address)
        ok, detail = answer.status_code < 500, f"HTTP {answer.status_code}"
    except httpx.HTTPError:
        ok, detail = False, "No answer yet"
    name = address.removeprefix("http://").removeprefix("https://").rstrip("/")
    return Evidence(
        ok=ok,
        label=f"{name} answers" if ok else f"{name} does not answer",
        detail=detail,
        took_ms=round((time.perf_counter() - started) * 1000, 1),
    )


async def wait_for(check: Callable[[], Awaitable[Evidence]], limit: float, pause: float = 0.25) -> Evidence:
    """Repeat a check until it passes or time runs out. The last observation is returned either way."""
    deadline = time.monotonic() + limit
    while True:
        seen = await check()
        if seen.ok or time.monotonic() >= deadline:
            return seen
        await asyncio.sleep(pause)
        pause = min(pause * 1.4, 1.5)
