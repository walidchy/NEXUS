"""How often the computer is measured, and for whom."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

import httpx
import pytest

from nexus.api.app import create_app
from nexus.application import monitor as module
from nexus.bootstrap import Nexus

TOKEN = "t" * 43


@pytest.fixture
async def client(nexus: Nexus) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(create_app(nexus, TOKEN))
    headers = {"authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=headers) as found:
        yield found


async def test_a_window_that_cannot_be_seen_is_nobody_who_watches(nexus: Nexus) -> None:
    monitor = nexus.monitor
    assert not monitor.watched
    async with nexus.bus.subscribe(watching=True):  # the large window
        assert monitor.watched
        monitor.windows_hidden(1)
        assert not monitor.watched
        async with nexus.bus.subscribe(watching=True):  # a phone, or a second window that is on the screen
            assert monitor.watched
            monitor.windows_hidden(2)
            assert not monitor.watched
        monitor.windows_hidden(0)
        assert monitor.watched


async def test_whoever_comes_back_does_not_wait_for_the_next_reading(nexus: Nexus) -> None:
    monitor = nexus.monitor
    async with nexus.bus.subscribe(watching=True):
        monitor.windows_hidden(1)
        watching = asyncio.create_task(monitor.watch())
        try:
            await asyncio.sleep(1.5)
            resting = len(monitor.history)
            assert resting == 1, "a hidden window is measured for every ten seconds"
            monitor.windows_hidden(0)
            async with asyncio.timeout(module.WATCHED / 2):
                while len(monitor.history) == resting:
                    await asyncio.sleep(0.01)
        finally:
            watching.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watching


async def test_the_shell_says_how_many_windows_are_hidden(nexus: Nexus, client: httpx.AsyncClient) -> None:
    async with nexus.bus.subscribe(watching=True):
        assert (await client.put("/api/machine/windows", json={"hidden": 1})).status_code == 204
        assert not nexus.monitor.watched
        assert (await client.put("/api/machine/windows", json={"hidden": 0})).status_code == 204
        assert nexus.monitor.watched
        for odd in ({"hidden": -1}, {"hidden": "some"}, {}, {"hidden": 1, "more": True}):
            assert (await client.put("/api/machine/windows", json=odd)).status_code == 422
