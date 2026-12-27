"""Readings of this computer through psutil. Nothing here decides anything."""

import contextlib
import os
import platform
import socket
import sys
import time
from pathlib import Path
from typing import Any

import psutil
from pydantic import BaseModel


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


class PortView(BaseModel):
    port: int
    address: str
    pid: int | None
    process: str | None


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
        psutil.cpu_percent(percpu=True)

    @staticmethod
    def _traffic() -> tuple[int, int]:
        """Bytes sent and received since the start. A computer without a network card has neither."""
        counters = psutil.net_io_counters()
        return (counters.bytes_sent, counters.bytes_recv) if counters else (0, 0)

    @staticmethod
    def describe() -> dict[str, Any]:
        return {
            "host": socket.gethostname(),
            "system": f"{platform.system()} {platform.release()}",
            "processor": platform.processor() or platform.machine(),
            "cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1,
            "threads": psutil.cpu_count() or 1,
            "memory": psutil.virtual_memory().total,
        }

    @staticmethod
    def drive() -> str:
        return Path(sys.executable).anchor if sys.platform == "win32" else "/"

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

    def processes(self, limit: int = 40, by: str = "cpu", grouped: bool = True) -> list[ProcessView]:
        """The busiest programs. CPU is a share of the whole machine, so it adds up to 100."""
        threads = psutil.cpu_count() or 1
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
            rows.append(
                ProcessView(
                    pid=process.pid,
                    name=info["name"].removesuffix(".exe"),
                    cpu=round(cpu, 1),
                    memory=round(info["memory_percent"] or 0, 1),
                    memory_bytes=info["memory_info"].rss if info["memory_info"] else 0,
                    user=(info["username"] or "").split("\\")[-1],
                    started_at=info["create_time"] or 0,
                )
            )
        self._processes = living
        if grouped:
            merged: dict[str, ProcessView] = {}
            for row in rows:
                same = merged.get(row.name)
                if same is None:
                    merged[row.name] = row
                    continue
                merged[row.name] = same.model_copy(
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
