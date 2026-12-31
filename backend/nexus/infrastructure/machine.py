"""Readings of this computer through psutil. Nothing here decides anything."""

import contextlib
import ctypes
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any, Literal

import psutil
from pydantic import BaseModel

from nexus.infrastructure import hardware


class Vitals(BaseModel):
    at: float
    cpu: float
    cores: list[float]
    memory: float
    memory_used: int
    memory_total: int
    swap: float
    disk: float
    disk_free: int
    disk_total: int
    sent: float
    received: float
    battery: float | None = None
    charging: bool | None = None
    battery_minutes: int | None = None
    uptime: int
    processes: int
    # The part of `cpu` that NEXUS takes itself, with its window and its models. Looked up now and then.
    own: float | None = None


class ProcessView(BaseModel):
    pid: int
    name: str
    cpu: float
    memory: float
    memory_bytes: int
    user: str
    started_at: float
    # Several processes with one name, such as a browser's tabs, are shown as one line.
    count: int = 1
    # NEXUS itself. All of its processes are one line, whatever each of them is called.
    own: bool = False


PartName = Literal["service", "model", "window"]


class Part(BaseModel):
    """One part of NEXUS, and what it takes at this moment. `cpu` is a share of the whole computer, as everywhere."""

    part: PartName
    cpu: float
    memory_bytes: int
    count: int


class PortView(BaseModel):
    port: int
    address: str
    pid: int | None
    process: str | None


# The program of the window: as it is installed, and as it is built from the source.
_WINDOW = frozenset({"nexus", "nexus-desktop"})
_ENGINE = "llama-server"
# What draws pages on a Mac, for Safari and every window with a page in it, and for Firefox.
_PAGES, _FIREFOX = "com.apple.WebKit", "plugin-container"
# Seconds between the two looks that make a share of the processor out of a sum of seconds. After a longer time the
# last look says nothing about this moment any more.
_APART, _STALE = 0.5, 12.0


def own_processes() -> dict[int, tuple[PartName, psutil.Process]]:
    """Every process of NEXUS itself, with the part it belongs to. What it runs for the user is not one of them."""
    me = psutil.Process()
    found: dict[int, tuple[PartName, psutil.Process]] = {me.pid: ("service", me)}
    for child in _children(me):
        if _called(child).startswith(_ENGINE):
            found |= {one.pid: ("model", one) for one in (child, *_children(child, recursive=True))}
    # The window starts the service, and the web view that draws its pages is made of half a dozen processes more.
    with contextlib.suppress(psutil.Error):
        parent = me.parent()
        if parent and _called(parent) in _WINDOW:
            below = {me.pid, *(one.pid for one in _children(me, recursive=True))}
            family = (parent, *_children(parent, recursive=True), *_pages_of(parent))
            found |= {one.pid: ("window", one) for one in family if one.pid not in below}
    return found


def _pages_of(window: psutil.Process) -> list[psutil.Process]:
    """On a Mac the system starts what draws the pages of a window, and only it knows for which window that was."""
    if sys.platform != "darwin":
        return []
    return [
        process
        for process in psutil.process_iter(["name"])
        if (process.info["name"] or "").startswith(_PAGES) and _responsible(process.pid) == window.pid
    ]


def _responsible(pid: int) -> int:
    """The process that macOS holds responsible for this one, or itself: nobody is for one that has just ended."""
    asked = getattr(ctypes.CDLL(None), "responsibility_get_pid_responsible_for_pid", None)
    found = int(asked(pid)) if asked else 0
    return found if found > 0 else pid


def _program(name: str, pid: int) -> str:
    """The program a process belongs to, by the name that people know. On a Mac its helpers have names of their own: most say
    whose they are, “Google Chrome Helper (Renderer)”, and for what draws the pages of Safari macOS is asked."""
    if sys.platform == "darwin" and " Helper" in name:
        return name.partition(" Helper")[0]
    if sys.platform == "darwin" and name.startswith((_PAGES, _FIREFOX)):
        with contextlib.suppress(psutil.Error):
            return psutil.Process(_responsible(pid)).name()
    return name


def _children(process: psutil.Process, recursive: bool = False) -> list[psutil.Process]:
    with contextlib.suppress(psutil.Error):
        return process.children(recursive=recursive)
    return []


def _called(process: psutil.Process) -> str:
    with contextlib.suppress(psutil.Error):
        return process.name().casefold().removesuffix(".exe")
    return ""


def address() -> str | None:
    """The address of this computer on its network. The system is only asked which way leads out: nothing is sent."""
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("198.51.100.1", 9))
        return str(probe.getsockname()[0])
    return None


class Machine:
    def __init__(self) -> None:
        self._last_net = self._traffic()
        self._last_at = time.monotonic()
        self._processes: dict[int, psutil.Process] = {}
        # The seconds of the processor each process of NEXUS had used at the last look, and what came out of it.
        self._spent: dict[int, float] = {}
        self._looked = -_STALE
        self._parts: list[Part] = []
        self._looking = threading.Lock()
        psutil.cpu_percent(percpu=True)

    @staticmethod
    def _traffic() -> tuple[int, int]:
        """Bytes sent and received since the start. A computer without a network card has neither."""
        counters = psutil.net_io_counters()
        return (counters.bytes_sent, counters.bytes_recv) if counters else (0, 0)

    @staticmethod
    def describe() -> dict[str, Any]:
        return {
            "host": hardware.name(),
            "system": hardware.system(),
            "processor": hardware.made_of()["processor"],
            "cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
            "threads": psutil.cpu_count() or 1,
            "memory": psutil.virtual_memory().total,
        }

    @staticmethod
    def drive() -> str:
        """Where the files of the user are. macOS keeps itself apart from them, in a place that is never full."""
        if sys.platform == "win32":
            return Path(sys.executable).anchor
        return "/System/Volumes/Data" if sys.platform == "darwin" else "/"

    def vitals(self) -> Vitals:
        cores = psutil.cpu_percent(percpu=True)
        memory, swap = psutil.virtual_memory(), psutil.swap_memory()
        disk = psutil.disk_usage(self.drive())
        net, moment = self._traffic(), time.monotonic()
        elapsed = max(moment - self._last_at, 0.05)
        sent = max(0, net[0] - self._last_net[0]) / elapsed
        received = max(0, net[1] - self._last_net[1]) / elapsed
        self._last_net, self._last_at = net, moment
        battery = None
        with contextlib.suppress(AttributeError, OSError, NotImplementedError):
            battery = psutil.sensors_battery()
        left = battery.secsleft if battery else None
        return Vitals(
            at=time.time(),
            cpu=round(sum(cores) / max(len(cores), 1), 1),
            cores=cores,
            memory=memory.percent,
            memory_used=memory.total - memory.available,
            memory_total=memory.total,
            swap=swap.percent,
            disk=disk.percent,
            disk_free=disk.free,
            disk_total=disk.total,
            sent=round(sent, 1),
            received=round(received, 1),
            battery=round(battery.percent, 1) if battery else None,
            charging=battery.power_plugged if battery else None,
            battery_minutes=left // 60 if left and left > 0 else None,
            uptime=int(time.time() - psutil.boot_time()),
            processes=len(psutil.pids()),
        )

    def own(self) -> list[Part]:
        """What NEXUS takes at this moment: its service, the models that run here, and its window with all it needs."""
        with self._looking:
            since = time.monotonic() - self._looked
            if since < _APART:
                return self._parts
            if since > _STALE:
                self._look_at_itself()
                time.sleep(_APART)
            return self._look_at_itself()

    def _look_at_itself(self) -> list[Part]:
        now, threads = time.monotonic(), psutil.cpu_count() or 1
        spent: dict[int, float] = {}
        rows: dict[PartName, list[tuple[float, int]]] = {}
        for pid, (part, process) in own_processes().items():
            with contextlib.suppress(psutil.Error), process.oneshot():
                times = process.cpu_times()
                spent[pid] = times.user + times.system
                # One that is new since the last look has used everything since then.
                used = max(0.0, spent[pid] - self._spent.get(pid, 0.0))
                rows.setdefault(part, []).append((used, process.memory_info().rss))
        elapsed = max(now - self._looked, 0.05)
        self._spent, self._looked = spent, now
        self._parts = [
            Part(
                part=part,
                cpu=round(100 * sum(used for used, _ in rows[part]) / elapsed / threads, 1),
                memory_bytes=sum(memory for _, memory in rows[part]),
                count=len(rows[part]),
            )
            for part in ("service", "model", "window")
            if part in rows
        ]
        return self._parts

    def processes(self, limit: int = 40, by: str = "cpu", grouped: bool = True) -> list[ProcessView]:
        """The busiest programs. CPU is a share of the whole machine, so it adds up to 100."""
        threads, own = psutil.cpu_count() or 1, own_processes()
        living: dict[int, psutil.Process] = {}
        rows: list[ProcessView] = []
        for process in psutil.process_iter(["pid", "name", "memory_info", "memory_percent", "username", "create_time"]):
            # cpu_percent compares with the previous call on the same object, so keep the objects.
            kept = self._processes.get(process.pid)
            if kept is None or kept != process:
                kept = process
            living[process.pid] = kept
            info = process.info
            if process.pid == 0 or not info["name"]:
                continue
            cpu = 0.0
            with contextlib.suppress(psutil.Error):
                cpu = kept.cpu_percent() / threads
            name = info["name"].removesuffix(".exe")
            if grouped:
                name = "NEXUS" if process.pid in own else _program(name, process.pid)
            rows.append(
                ProcessView(
                    pid=process.pid,
                    name=name,
                    cpu=round(cpu, 1),
                    memory=round(info["memory_percent"] or 0, 1),
                    memory_bytes=info["memory_info"].rss if info["memory_info"] else 0,
                    user=(info["username"] or "").split("\\")[-1],
                    started_at=info["create_time"] or 0,
                    own=process.pid in own,
                )
            )
        self._processes = living
        if grouped:
            merged: dict[tuple[str, bool], ProcessView] = {}
            for row in rows:
                same = merged.get((row.name, row.own))
                if same is None:
                    merged[row.name, row.own] = row
                    continue
                merged[row.name, row.own] = same.model_copy(
                    update={
                        "cpu": round(same.cpu + row.cpu, 1),
                        "memory": round(same.memory + row.memory, 1),
                        "memory_bytes": same.memory_bytes + row.memory_bytes,
                        "count": same.count + 1,
                        "started_at": min(same.started_at, row.started_at),
                    }
                )
            rows = list(merged.values())
        rows.sort(
            key=lambda row: (row.cpu, row.memory) if by == "cpu" else (row.memory, row.cpu),
            reverse=True,
        )
        return rows[:limit]

    @staticmethod
    def ports() -> list[PortView]:
        """Ports that programs on this computer are listening on."""
        found: dict[int, PortView] = {}
        try:
            links = psutil.net_connections(kind="tcp")
        except psutil.AccessDenied:
            links = [
                link._replace(pid=process.pid) if hasattr(link, "pid") else link
                for process in psutil.process_iter()
                for link in _own_links(process)
            ]
        for link in links:
            if link.status != psutil.CONN_LISTEN or not link.laddr:
                continue
            pid = getattr(link, "pid", None)
            name = None
            with contextlib.suppress(psutil.Error, TypeError):
                name = psutil.Process(pid).name().removesuffix(".exe") if pid else None
            known = found.get(link.laddr.port)
            if known is None or (known.process is None and name):
                found[link.laddr.port] = PortView(port=link.laddr.port, address=link.laddr.ip, pid=pid, process=name)
        return sorted(found.values(), key=lambda row: row.port)

    @staticmethod
    def inside(folder: str) -> list[psutil.Process]:
        """Processes whose program lies in this folder."""
        return [
            process
            for process in psutil.process_iter(["exe"])
            if (process.info["exe"] or "").startswith(f"{folder.rstrip('/')}/")
        ]

    @staticmethod
    def find(name: str) -> list[psutil.Process]:
        """Processes of the current user whose program has this name."""
        wanted = name.casefold().removesuffix(".exe").replace(" ", "")
        me = psutil.Process(os.getpid())
        own = {me.pid, *(parent.pid for parent in me.parents())}
        found = []
        for process in psutil.process_iter(["name", "username"]):
            program = (process.info["name"] or "").casefold().removesuffix(".exe").replace(" ", "")
            if (
                program
                and (program == wanted or (len(wanted) >= 4 and program.startswith(wanted)))
                and process.pid not in own
            ):
                found.append(process)
        return found


def _own_links(process: psutil.Process) -> list[Any]:
    with contextlib.suppress(psutil.Error):
        return list(process.net_connections(kind="tcp"))
    return []
