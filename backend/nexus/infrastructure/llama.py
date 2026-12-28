"""The engine of llama.cpp: one process for one model, behind a key of its own, that never outlives NEXUS.

It answers on this computer only. Who starts it decides when it is needed and when its memory is given back.
"""

import os
import secrets
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import psutil

from nexus.infrastructure.leash import Leash, before_start


class EngineError(Exception):
    """Why the engine did not start, in words for the user."""


def binary_in(folder: Path) -> Path:
    return folder / ("llama-server.exe" if sys.platform == "win32" else "llama-server")


@dataclass(frozen=True, slots=True)
class Engine:
    process: "subprocess.Popen[bytes]"
    address: str
    key: str

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"}

    def stop(self) -> None:
        if not self.alive:
            return
        self.process.terminate()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def launch(folder: Path, leash: Leash, weights: Path, context: int, *more: str) -> Engine:
    """Start it. It answers as soon as the model is read, which the caller waits for."""
    key, port = secrets.token_urlsafe(24), _free_port()
    arguments = [
        *("--model", str(weights)),
        *("--host", "127.0.0.1", "--port", str(port)),
        *("--ctx-size", str(context), "--threads", str(_threads()), "--parallel", "1"),
        *("--jinja", "--no-webui", "--log-disable", "--no-warmup"),
        # Whole conversations that are over, up to eight gigabytes of them, unless it is told not to.
        *("--cache-ram", "0"),
        *more,
    ]
    # The key goes through the environment. A command line can be read by other programs.
    environment = {**os.environ, "LLAMA_API_KEY": key, "LD_LIBRARY_PATH": str(folder)}
    environment.pop("NEXUS_TOKEN", None)
    # It works while the user waits for it, so it gets its ordinary share of the processor.
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW
    try:
        process = subprocess.Popen(
            [str(binary_in(folder)), *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment,
            cwd=folder,
            creationflags=flags,
            preexec_fn=before_start(),
        )
    except OSError as error:
        raise EngineError(error.strerror or str(error)) from error
    leash.hold(process)
    return Engine(process, f"http://127.0.0.1:{port}", key)


def _threads() -> int:
    everything = os.cpu_count() or 2
    return max(2, (psutil.cpu_count(logical=False) or 2) - 1) if everything > 4 else everything


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
