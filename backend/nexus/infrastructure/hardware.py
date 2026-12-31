"""What this computer is made of: processor, memory, graphics card, sound devices. Read, never changed.

It decides nothing here. A report carries it, so that a number such as "three seconds to an answer" can be read
next to the machine it was measured on.
"""

import contextlib
import ctypes
import functools
import platform
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

_DISPLAY_ADAPTERS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def system() -> str:
    """The system by the name and the number that its user knows: “Windows 11”, “macOS 15.6”."""
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    return f"{platform.system()} {platform.release()}"


@functools.cache
def name() -> str:
    """What this computer is called. The owner of a Mac gave it a name, and the network has another one made of it."""
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            asked = ["/usr/sbin/scutil", "--get", "ComputerName"]
            given = subprocess.run(asked, capture_output=True, text=True, timeout=3, check=True).stdout.strip()
            if given:
                return given
    return socket.gethostname().removesuffix(".local")


def _known_to_the_mac(name: str) -> bytes:
    """What the core of macOS says of the computer under this name, or nothing."""
    if sys.platform != "darwin":
        return b""
    library, size = ctypes.CDLL(None), ctypes.c_size_t(0)
    if library.sysctlbyname(name.encode(), None, ctypes.byref(size), None, 0):
        return b""
    room = ctypes.create_string_buffer(size.value)
    library.sysctlbyname(name.encode(), room, ctypes.byref(size), None, 0)
    return room.raw[: size.value]


def _processor() -> str:
    if sys.platform == "darwin":
        return _known_to_the_mac("machdep.cpu.brand_string").rstrip(b"\0").decode() or platform.machine()
    if sys.platform == "win32":
        import winreg

        with (
            contextlib.suppress(OSError),
            winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key,
        ):
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    with contextlib.suppress(OSError):
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


@dataclass(frozen=True, slots=True)
class Cores:
    """The cores of the processor. Where all of them are alike, all of them are fast ones."""

    fast: int
    slow: int
    # How many things it does at the same time, by the account of the system. A fast core often does two.
    threads: int

    @property
    def all(self) -> int:
        return self.fast + self.slow


@functools.cache
def cores() -> Cores:
    """How many cores of each kind there are. A system that does not tell them apart has only fast ones."""
    threads = psutil.cpu_count() or 1
    kinds: list[int] = []
    with contextlib.suppress(OSError, ValueError, AttributeError):
        if sys.platform == "win32":
            kinds = _kinds_from_windows(_described_by_windows())
        elif sys.platform == "darwin":
            kinds = _kinds_from_a_mac(_known_to_the_mac)
        else:
            kinds = _kinds_from_linux(_SYSTEM)
    if not kinds:
        return Cores(psutil.cpu_count(logical=False) or threads, 0, threads)
    fast = kinds.count(max(kinds))
    return Cores(fast, len(kinds) - fast, threads)


_SYSTEM = Path("/sys/devices")


def _described_by_windows() -> bytes:
    if sys.platform != "win32":
        return b""
    kernel, size = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_ulong(0)
    ask = kernel.GetLogicalProcessorInformationEx
    ask(0, None, ctypes.byref(size))  # RelationProcessorCore. It only says how much room the answer needs
    room = ctypes.create_string_buffer(size.value)
    if not ask(0, room, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return room.raw[: size.value]


def _kinds_from_windows(described: bytes) -> list[int]:
    """The class of each core. A higher number is a faster core, and on most processors every core has the same."""
    kinds, place = [], 0
    while place + 10 <= len(described):
        # Every entry begins with its kind and its length, four bytes each. One for a core goes on with a byte of
        # flags and the byte for its class.
        relation, length = (int.from_bytes(described[place + at : place + at + 4], "little") for at in (0, 4))
        if relation == 0:
            kinds.append(described[place + 9])
        place += max(length, 10)
    return kinds


def _kinds_from_linux(system: Path) -> list[int]:
    """The same from the lists that Linux keeps where a processor has two kinds of cores, and nowhere else."""
    kinds: list[int] = []
    for kind, name in ((1, "cpu_core"), (0, "cpu_atom")):
        listed = system / name / "cpus"
        if not listed.is_file():
            return []
        cores = {
            (system / "system" / "cpu" / f"cpu{one}" / "topology" / "thread_siblings_list").read_text(encoding="ascii")
            for one in _numbers(listed.read_text(encoding="ascii"))
        }
        kinds += [kind] * len(cores)
    return kinds


def _kinds_from_a_mac(ask: Callable[[str], bytes]) -> list[int]:
    """A Mac counts its cores by level, the fast ones first. One with a processor by Intel has no levels."""
    levels = int.from_bytes(ask("hw.nperflevels"), "little")
    counts = [int.from_bytes(ask(f"hw.perflevel{level}.physicalcpu"), "little") for level in range(levels)]
    return [kind for level, count in enumerate(counts) for kind in [levels - level] * count]


def _numbers(written: str) -> list[int]:
    """`0-3,8` as Linux writes it."""
    ranges = [part.split("-") for part in written.strip().split(",") if part]
    return [one for ends in ranges for one in range(int(ends[0]), int(ends[-1]) + 1)]


def _graphics() -> list[dict[str, Any]]:
    """Every graphics card with its own memory. Windows writes both down for each display adapter."""
    found: list[dict[str, Any]] = []
    if sys.platform == "darwin":
        # It is a part of the processor, and uses the same memory.
        return [{"name": _processor(), "memory_gb": None}] if platform.machine() == "arm64" else found
    if sys.platform == "win32":
        import winreg

        with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_ADAPTERS) as adapters:
            for index in range(winreg.QueryInfoKey(adapters)[0]):
                with contextlib.suppress(OSError), winreg.OpenKey(adapters, winreg.EnumKey(adapters, index)) as card:
                    name = str(winreg.QueryValueEx(card, "DriverDesc")[0])
                    memory: float | None = None
                    with contextlib.suppress(OSError):
                        size = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")[0]
                        memory = round(int.from_bytes(size, "little") / 2**30, 1) if isinstance(size, bytes) else None
                        memory = round(size / 2**30, 1) if isinstance(size, int) else memory
                    found.append({"name": name, "memory_gb": memory})
        return found
    if tool := shutil.which("nvidia-smi"):
        with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
            asked = [tool, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
            answer = subprocess.run(asked, capture_output=True, text=True, timeout=5, check=True).stdout
            for line in answer.splitlines():
                name, megabytes = line.rsplit(",", 1)
                found.append({"name": name.strip(), "memory_gb": round(float(megabytes) / 1024, 1)})
    return found


@functools.cache
def _fixed() -> dict[str, Any]:
    return {
        "system": system(),
        "processor": _processor(),
        "cores": cores().all,
        "slow_cores": cores().slow,
        "threads": cores().threads,
        "memory_gb": round(psutil.virtual_memory().total / 2**30, 1),
        "graphics": _graphics(),
    }


def made_of() -> dict[str, Any]:
    """The system, the processor, the memory and the graphics cards. They do not change while it runs."""
    return _fixed()


def _sound() -> dict[str, Any]:
    """The devices the system would use, and how long a sound takes to leave the loudspeaker by its own account."""
    try:
        import sounddevice
    except (ImportError, OSError):
        return {"available": False}

    def device(kind: str) -> dict[str, Any] | None:
        with contextlib.suppress(Exception):  # PortAudio raises its own error when there is no such device
            found = sounddevice.query_devices(kind=kind)
            return {
                "name": str(found["name"]),
                "rate": int(found["default_samplerate"]),
                "latency_ms": round(1000 * float(found[f"default_low_{kind}_latency"])),
            }
        return None

    names: dict[str, list[str]] = {"input": [], "output": []}
    with contextlib.suppress(Exception):
        for found in sounddevice.query_devices():
            for kind in names:
                if found[f"max_{kind}_channels"] > 0 and found["name"] not in names[kind]:
                    names[kind].append(str(found["name"]))
    return {
        "available": True,
        "microphone": device("input"),
        "loudspeaker": device("output"),
        "microphones": len(names["input"]),
        "loudspeakers": len(names["output"]),
    }


def plenty() -> bool:
    """Whether there is so much free memory that a large model may stay in it for a while without anybody missing it."""
    memory = psutil.virtual_memory()
    return bool(memory.available >= max(3 << 30, memory.total // 4))


def hands() -> int:
    """How many threads read a sentence or say one: a fast core each, and four at most.

    The work is cut into equal parts, and the slowest thread decides when all are done. A slow core does less than half of
    what a fast one does, so two fast ones are done sooner than two fast and two slow ones together."""
    return max(2, min(4, cores().fast))


def probe() -> dict[str, Any]:
    return {**_fixed(), "sound": _sound()}


def processes() -> dict[str, int]:
    """How many of NEXUS's own programs run right now. More than one service means two ears and two voices."""
    count = {"service": 0, "window": 0, "model": 0}
    for process in psutil.process_iter(["name", "cmdline"]):
        name = (process.info.get("name") or "").lower()
        line = " ".join(process.info.get("cmdline") or []).lower()
        if name.startswith("nexus-service") or ("nexus" in line and " serve" in line and "python" in name):
            count["service"] += 1
        elif name in {"nexus.exe", "nexus-desktop", "nexus-desktop.exe", "nexus"}:
            count["window"] += 1
        elif name.startswith("llama-server"):
            count["model"] += 1
    return count


def written(found: dict[str, Any]) -> str:
    cards = ", ".join(
        f"{card['name']}" + (f" ({card['memory_gb']} GB)" if card.get("memory_gb") else "")
        for card in found["graphics"]
    )
    sound, slow = found["sound"], found["slow_cores"]
    kinds = f" ({found['cores'] - slow} fast and {slow} slow)" if slow else ""
    lines = [
        f"{found['system']}, {found['processor']}, {found['cores']} cores{kinds} and {found['threads']} threads, "
        f"{found['memory_gb']} GB of memory.",
        f"Graphics: {cards or 'none found'}.",
    ]
    if not sound.get("available"):
        lines.append("Sound: this computer has no sound system that NEXUS can use.")
    else:
        for label, key in (("Microphone", "microphone"), ("Loudspeaker", "loudspeaker")):
            device = sound.get(key)
            lines.append(
                f"{label}: {device['name']}, {device['rate']} Hz, {device['latency_ms']} ms by its own account."
                if device
                else f"{label}: none."
            )
    return "\n".join(lines)
