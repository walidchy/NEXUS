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

from nexus.infrastructure import hardware
from nexus.infrastructure.leash import Leash, before_start, sweep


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


def launch(folder: Path, leash: Leash, weights: Path, context: int, *more: str, graphics: bool = True) -> Engine:
    """Start it. It answers as soon as the model is read, which the caller waits for.

    Without `graphics` the processor does all of it, also where the engine knows a graphics card, as on a Mac. Getting that
    one ready takes a moment at every start and half a minute at the first, and a small model is done before.
    """
    sweep(binary_in(folder).resolve())
    key, port = secrets.token_urlsafe(24), _free_port()
    writing, reading = threads(hardware.cores())
    arguments = [
        *("--model", str(weights)),
        *("--host", "127.0.0.1", "--port", str(port)),
        *("--ctx-size", str(context), "--parallel", "1"),
        *("--threads", str(writing), "--threads-batch", str(reading)),
        *("--jinja", "--no-webui", "--log-disable", "--no-warmup", "--metrics"),
        # Whole conversations that are over, up to eight gigabytes of them, unless it is told not to.
        *("--cache-ram", "0"),
        *(() if graphics else ("--device", "none")),
        *more,
    ]
    # The key goes through the environment. A command line can be read by other programs.
    environment = {**os.environ, "LLAMA_API_KEY": key, "LD_LIBRARY_PATH": str(folder)}
    environment.pop("NEXUS_TOKEN", None)
    if not graphics:
        environment["GGML_METAL_DEVICES"] = "0"
    # It works while the user waits for it, so it gets its ordinary share of the processor. With a lower priority it is
    # reported to stay on the slow cores of a processor that has two kinds. That its threads may use the fast ones,
    # although they belong to no window, the engine tells Windows by itself.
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


def threads(cores: hardware.Cores) -> tuple[int, int]:
    """How many threads write an answer, and how many read what comes before it.

    Reading ends sooner with every core that helps, and one is left to the rest of the computer. Writing goes through
    the whole model for every word, so with a few fast cores it already waits for the memory, and more of them would
    keep the processor busy for little. A slow core does about half of what a fast one does: two of them stand in for
    each fast one that is missing. More than half of the processor is never taken.

    A small processor needs all it has: on five kinds of servers with two cores, three threads of four wrote between 0.84
    and 1.04 times as fast as all of them (`scripts/threads.py`).
    """
    if cores.threads <= 4:
        return cores.threads, cores.threads
    reading = max(2, cores.all - 1)
    fast = min(cores.fast, _FEW)
    writing = fast + min(cores.slow, 2 * (_FEW - fast))
    return max(2, min(writing, reading, cores.threads // 2)), reading


# So many fast cores write.
_FEW = 4


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
