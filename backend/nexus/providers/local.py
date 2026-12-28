"""The built-in model: llama.cpp on this computer's processor, started when needed.

Before its first word a model reads its instructions and its tools. On a laptop that takes from twenty seconds to two
minutes, every time the model is started, and the words are the same every time. So what it has made of them is kept
in a file, and put back in a fifth of a second.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import psutil

from nexus.infrastructure.leash import Leash, before_start
from nexus.providers.base import Call, LanguageModel, ModelError, Offer, Turn
from nexus.providers.openai import OpenAICompatible

log = logging.getLogger(__name__)
# The engine remembers the last places it can go back to, some thirty of them, and a request uses up to three. After
# this many in one conversation the instructions may be gone from its memory, and are put back from the file.
_PUSHED_OUT = 8
_FREE = 2 * 1024**3  # bytes the disk must have left before such a file is written
_FORGOTTEN = 30 * 86_400.0  # seconds after which the file of another model is let go


class LocalModel(LanguageModel):
    private = True

    def __init__(
        self,
        engine: Path,
        weights: Path,
        label: str,
        idle: float = 1800,
        clock: Callable[[], float] = time.monotonic,
        context: int = 8192,
        kept: Path | None = None,
    ) -> None:
        self._engine, self._weights, self.label = engine, weights, label
        self.called = label
        self.context = context
        # The folder for what it has made of its instructions. They hold the user's name and folder, and no request.
        self._kept = kept
        # Which instructions the engine holds since it started, the requests since then, and what the last one said.
        self._holds, self._asked = "", 0
        self._last: list[str] = []
        self._reading = asyncio.Lock()
        self._idle, self._clock = idle, clock
        self._process: subprocess.Popen[bytes] | None = None
        self._leash = Leash()
        self._client: OpenAICompatible | None = None
        self._slot: httpx.AsyncClient | None = None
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
                "--no-warmup",
                # Whole conversations that are over, up to eight gigabytes of them, unless it is told not to.
                "--cache-ram",
                "0",
            ]
            if self._kept:
                self._kept.mkdir(parents=True, exist_ok=True)
                argv += ["--slot-save-path", str(self._kept)]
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
            self._holds, self._asked, self._last = "", 0, []
            self._slot = httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}",
                headers={"Authorization": f"Bearer {key}"},
                timeout=60,
                trust_env=False,
            )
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

    async def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        client = await self.wake()
        self._busy += 1
        try:
            said = [turn["content"] for turn in turns]
            goes_on = said[: len(self._last)] == self._last
            if turns[0]["role"] == "system" and (not self._holds or (not goes_on and self._asked >= _PUSHED_OUT)):
                await self._read(client, turns[:1], tools)
            self._last, self._asked = said, self._asked + 1
            async for piece in client.converse(turns, tools, limit):
                yield piece
        finally:
            self._busy -= 1
            self._used = self._clock()

    # -- what it has read ---------------------------------------------------------------------

    async def prepare(self, opening: list[Turn], tools: list[Offer]) -> None:
        client = await self.wake()
        if self._holds == self._name_of(opening[0], tools) and self._asked < _PUSHED_OUT:
            return  # it holds them, and perhaps a conversation after them
        self._busy += 1
        try:
            await self._read(client, opening, tools)
        finally:
            self._busy -= 1
            self._used = self._clock()

    def has_read(self, opening: list[Turn], tools: list[Offer]) -> bool:
        """Whether these instructions were read before, on this computer and by this model."""
        return self._kept is not None and (self._kept / self._name_of(opening[0], tools)).is_file()

    def _name_of(self, instructions: Turn, tools: list[Offer]) -> str:
        """The name of the file for these instructions: another engine, model or word makes it another file."""
        said = json.dumps([self._engine.name, self._weights.name, self.context, instructions["content"], tools])
        return f"{self._weights.stem}-{hashlib.sha256(said.encode()).hexdigest()[:20]}.read"

    async def _read(self, client: OpenAICompatible, opening: list[Turn], tools: list[Offer]) -> None:
        """Have the instructions in the memory of the engine: from the file, or by reading them once more."""
        name = self._name_of(opening[0], tools)
        async with self._reading:
            if not await self._slots("restore", name):
                await self._read_out(client, opening[:1], tools)
                await self._keep(name)
            if len(opening) > 1:
                await self._read_out(client, opening, tools)
            self._holds, self._asked = name, 0

    @staticmethod
    async def _read_out(client: OpenAICompatible, turns: list[Turn], tools: list[Offer]) -> None:
        async for _ in client.converse([*turns, {"role": "user", "content": "."}], tools, 1):
            pass

    async def _keep(self, name: str) -> None:
        """Write down what was read. One file is kept for each model: the one for the instructions of today."""
        if self._kept is None:
            return
        try:
            if shutil.disk_usage(self._kept).free < _FREE:
                return
            for old in self._kept.glob("*.read*"):
                if old.name.startswith(f"{self._weights.stem}-") or time.time() - old.stat().st_mtime > _FORGOTTEN:
                    old.unlink(missing_ok=True)
            if await self._slots("save", f"{name}.part"):
                (self._kept / f"{name}.part").replace(self._kept / name)
        except OSError as error:
            log.info("What the model read could not be kept: %s", error)

    async def _slots(self, action: str, name: str) -> bool:
        if self._kept is None or self._slot is None or (action == "restore" and not (self._kept / name).is_file()):
            return False
        try:
            answer = await self._slot.post("/slots/0", params={"action": action}, json={"filename": name})
        except httpx.HTTPError as error:
            log.info("The engine did not %s what it read: %s", action, error)
            return False
        if answer.is_error:
            # A file that was cut off, or one an engine of another kind wrote. It is read again and written anew.
            log.info("The engine did not %s what it read: %s", action, answer.text[:200])
            with contextlib.suppress(OSError):
                (self._kept / name).unlink(missing_ok=True)
        return answer.is_success

    async def rest(self) -> None:
        """Give the memory back, unless somebody has asked something in the meantime."""
        if not self._busy and not self._asked:
            await self._stop()

    async def _stop(self) -> None:
        process, self._process = self._process, None
        client, self._client = self._client, None
        slot, self._slot = self._slot, None
        if slot:
            await slot.aclose()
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
