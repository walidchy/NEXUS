"""Keeps the servers that NEXUS starts: their output, their port, and a clean end."""

import asyncio
import contextlib
import os
import signal
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import psutil
from pydantic import BaseModel

from nexus.application.bus import Bus
from nexus.domain.clock import new_id, stamp
from nexus.infrastructure.hosts.base import HostError

LOG_LINES = 600
_GRACE = 6.0


class RunView(BaseModel):
    """A supervised program as the interface shows it."""

    id: str
    project: str
    role: str
    label: str
    command: str
    pid: int
    port: int | None
    state: Literal["running", "exited"]
    exit_code: int | None
    started_at: str


@dataclass
class Run:
    id: str
    project: str
    role: str
    label: str
    argv: tuple[str, ...]
    cwd: Path
    process: asyncio.subprocess.Process
    started_at: str
    port: int | None = None
    log: deque[str] = field(default_factory=lambda: deque(maxlen=LOG_LINES))
    reader: asyncio.Task[None] | None = None

    @property
    def alive(self) -> bool:
        return self.process.returncode is None

    def view(self) -> RunView:
        return RunView(
            id=self.id,
            project=self.project,
            role=self.role,
            label=self.label,
            command=subprocess.list2cmdline(self.argv),
            pid=self.process.pid,
            port=self.port,
            state="running" if self.alive else "exited",
            exit_code=self.process.returncode,
            started_at=self.started_at,
        )

    def listening(self) -> list[int]:
        """Ports held by this program or anything it started, smallest first."""
        ports: set[int] = set()
        with contextlib.suppress(psutil.Error):
            root = psutil.Process(self.process.pid)
            for process in (root, *root.children(recursive=True)):
                with contextlib.suppress(psutil.Error):
                    for link in process.net_connections(kind="inet"):
                        if link.status == psutil.CONN_LISTEN and link.laddr:
                            ports.add(link.laddr.port)
        return sorted(ports)

    def tail(self, lines: int = 12) -> str:
        return "\n".join(list(self.log)[-lines:])


class Supervisor:
    def __init__(self, bus: Bus) -> None:
        self._bus = bus
        self._runs: dict[str, Run] = {}

    @property
    def runs(self) -> list[Run]:
        return list(self._runs.values())

    def find(self, project: str, role: str) -> Run | None:
        """The live run of this part of a project, if NEXUS started it."""
        return next(
            (run for run in self._runs.values() if run.alive and run.project == project and run.role == role),
            None,
        )

    def get(self, id: str) -> Run | None:
        return self._runs.get(id)

    async def start(
        self,
        project: str,
        role: str,
        label: str,
        argv: tuple[str, ...],
        cwd: Path,
        extra: dict[str, str] | None = None,
    ) -> Run:
        environment = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "FORCE_COLOR": "0",
            "NO_COLOR": "1",
            "BROWSER": "none",
        }
        # The interface's own token must never reach a program it starts.
        environment.pop("NEXUS_TOKEN", None)
        environment.update(extra or {})
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=sys.platform != "win32",
                creationflags=flags,
                limit=256 * 1024,
            )
        except OSError as error:
            raise HostError(f"{Path(argv[0]).name} did not start: {error.strerror or error}.") from error
        run = Run(new_id("run"), project, role, label, argv, cwd, process, stamp())
        self._runs = {id: old for id, old in self._runs.items() if old.alive or old.label != label}
        self._runs[run.id] = run
        run.reader = asyncio.create_task(self._follow(run), name=f"follow {label}")
        self._bus.publish("run.started", run.view())
        return run

    async def _follow(self, run: Run) -> None:
        assert run.process.stdout is not None
        pending: list[str] = []

        def flush() -> None:
            if pending:
                self._bus.publish("run.output", {"id": run.id, "lines": list(pending)})
                pending.clear()

        while True:
            try:
                # Lines travel in small groups. A quiet program still delivers its last ones.
                async with asyncio.timeout(0.2 if pending else None):
                    line = await run.process.stdout.readline()
            except TimeoutError:
                flush()
                continue
            except ValueError:
                # One line longer than the limit. Skip what is buffered and keep following.
                line = b"[a very long line was skipped]\n"
            if not line:
                break
            text = line.decode(errors="replace").rstrip()
            run.log.append(text)
            pending.append(text)
            if len(pending) >= 50:
                flush()
        flush()
        await run.process.wait()
        self._bus.publish("run.exited", run.view())

    async def stop(self, run: Run) -> None:
        """Ask politely, then insist. The whole tree ends: reloaders leave children behind."""
        if not run.alive:
            return
        tree: list[psutil.Process] = []
        with contextlib.suppress(psutil.Error):
            root = psutil.Process(run.process.pid)
            tree = [root, *root.children(recursive=True)]
        with contextlib.suppress(ProcessLookupError, OSError):
            if sys.platform == "win32":
                run.process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(run.process.pid, signal.SIGTERM)
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(_GRACE):
                await run.process.wait()
        for process in tree:
            with contextlib.suppress(psutil.Error):
                process.kill()
        await run.process.wait()
        if run.reader:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(2):
                    await asyncio.shield(run.reader)

    async def stop_all(self) -> list[Run]:
        living = [run for run in self._runs.values() if run.alive]
        await asyncio.gather(*(self.stop(run) for run in living))
        return living
