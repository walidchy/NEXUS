"""The built-in model: llama.cpp on this computer's processor, started when needed."""

import asyncio
import contextlib
import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import psutil

from nexus.infrastructure.leash import Leash, before_start
from nexus.providers.base import Call, LanguageModel, ModelError, Offer, Turn
from nexus.providers.openai import OpenAICompatible

# How long the model stays in memory after its last answer. Loading it again costs the next answer seconds.
IDLE_SECONDS = 1800


class LocalModel(LanguageModel):
    private = True

    def __init__(
        self,
        engine: Path,
        weights: Path,
        label: str,
        idle: float = IDLE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        context: int = 8192,
    ) -> None:
        self._engine, self._weights, self.label = engine, weights, label
        self.context = context
        self._idle, self._clock = idle, clock
        self._process: subprocess.Popen[bytes] | None = None
        self._leash = Leash()
        self._client: OpenAICompatible | None = None
        self._starting = asyncio.Lock()
        self._used = clock()
        self._busy = 0
        self._sleeper: asyncio.Task[None] | None = None

    @property
    def awake(self) -> bool:
        return self._process is not None and self._process.poll() is None

    async def ready(self) -> bool:
        return self._binary().is_file() and self._weights.is_file()

    def _binary(self) -> Path:
        return self._engine / ("llama-server.exe" if sys.platform == "win32" else "llama-server")

    async def wake(self) -> OpenAICompatible:
        """Start the engine if it sleeps. The first answer waits for the model to load."""
        async with self._starting:
            if self.awake and self._client:
                return self._client
            if not await self.ready():
                raise ModelError("The built-in model is not installed. Get it in Settings.")
            key, port = secrets.token_urlsafe(24), _free_port()
            threads = (
                max(2, (psutil.cpu_count(logical=False) or 2) - 1) if (os.cpu_count() or 2) > 4 else os.cpu_count() or 2
            )
            argv = [
                str(self._binary()),
                "--model",
                str(self._weights),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--ctx-size",
                str(self.context),
                "--threads",
                str(threads),
                "--parallel",
                "1",
                "--jinja",
                "--no-webui",
                "--log-disable",
            ]
            # It works while the user waits for it, so it gets its ordinary share of the processor.
            flags = 0
            if sys.platform == "win32":
                flags = subprocess.CREATE_NO_WINDOW
            # The key goes through the environment. A command line can be read by other programs.
            environment = {**os.environ, "LLAMA_API_KEY": key, "LD_LIBRARY_PATH": str(self._engine)}
            environment.pop("NEXUS_TOKEN", None)
            try:
                self._process = await asyncio.to_thread(
                    subprocess.Popen,
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=environment,
                    cwd=self._engine,
                    creationflags=flags,
                    preexec_fn=before_start(),
                )
                self._leash.hold(self._process)
            except OSError as error:
                raise ModelError(f"The built-in model did not start: {error.strerror or error}.") from error
            await self._loaded(port)
            self._client = OpenAICompatible(
                f"http://127.0.0.1:{port}/v1",
                "local",
                key,
                label=self.label,
                extra={"chat_template_kwargs": {"enable_thinking": False}},
            )
            self._used = self._clock()
            if self._sleeper is None or self._sleeper.done():
                self._sleeper = asyncio.create_task(self._sleep_when_idle(), name="local model idle")
            return self._client

    async def _loaded(self, port: int) -> None:
        deadline = time.monotonic() + 120
        async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
            while time.monotonic() < deadline:
                if not self.awake:
                    raise ModelError("The built-in model stopped while loading. There may not be enough free memory.")
                with contextlib.suppress(httpx.HTTPError):
                    if (await client.get(f"http://127.0.0.1:{port}/health")).status_code == 200:
                        return
                await asyncio.sleep(0.2)
        await self.close()
        raise ModelError("The built-in model took too long to load.")

    async def _sleep_when_idle(self) -> None:
        """Give the memory back when nobody has asked anything for a while."""
        while self.awake:
            await asyncio.sleep(min(self._idle, 15))
            if not self._busy and self._clock() - self._used >= self._idle:
                await self._stop()

    async def stream(
        self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600
    ) -> AsyncIterator[str]:
        client = await self.wake()
        self._busy += 1
        try:
            async for piece in client.stream(turns, schema, limit):
                yield piece
        finally:
            self._busy -= 1
            self._used = self._clock()

    async def converse(self, turns: list[Turn], tools: list[Offer], limit: int = 800) -> AsyncIterator[str | Call]:
        client = await self.wake()
        self._busy += 1
        try:
            async for piece in client.converse(turns, tools, limit):
                yield piece
        finally:
            self._busy -= 1
            self._used = self._clock()

    async def _stop(self) -> None:
        process, self._process = self._process, None
        client, self._client = self._client, None
        if client:
            await client.close()
        if process and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, 5)
            except subprocess.TimeoutExpired:
                process.kill()

    async def close(self) -> None:
        if self._sleeper and self._sleeper is not asyncio.current_task():
            self._sleeper.cancel()
        await self._stop()


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
