"""What this computer is made of: processor, memory, graphics card, sound devices. Read, never changed.

It decides nothing here. A report carries it, so that a number such as "three seconds to an answer" can be read
next to the machine it was measured on.
"""

import contextlib
import functools
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil

_DISPLAY_ADAPTERS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _processor() -> str:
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


def _graphics() -> list[dict[str, Any]]:
    """Every graphics card with its own memory. Windows writes both down for each display adapter."""
    found: list[dict[str, Any]] = []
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
        "system": f"{platform.system()} {platform.release()}",
        "processor": _processor(),
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(logical=True),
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
    sound = found["sound"]
    lines = [
        f"{found['system']}, {found['processor']}, {found['cores'] or '?'} cores and {found['threads']} threads, "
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
