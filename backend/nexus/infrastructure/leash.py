"""Ties a helper process to this one, so it cannot outlive a crash and keep a gigabyte of memory.

Programs the user asked for are not tied: they belong to the user and are stopped by name.
"""

import contextlib
import ctypes
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil


def before_start() -> Callable[[], None] | None:
    """For `preexec_fn`: Linux ends the child when its parent is gone."""
    if sys.platform != "linux":
        return None
    library = ctypes.CDLL(None, use_errno=True)

    def tie() -> None:
        library.prctl(1, 15, 0, 0, 0)  # PR_SET_PDEATHSIG, SIGTERM

    return tie


def sweep(program: Path) -> int:
    """macOS has no way to tie a child to its parent. After a crash the first process of the system adopts it, and there it
    is found and ended before the next one starts. Says how many there were."""
    if sys.platform != "darwin":
        return 0
    left = 0
    for process in psutil.process_iter(["ppid"]):
        with contextlib.suppress(psutil.Error):
            if process.info["ppid"] == 1 and process.exe() == str(program):
                process.kill()
                left += 1
    return left


class Leash:
    """On Windows, a job object that ends its members when the last handle to it closes."""

    def __init__(self) -> None:
        self._job: Any = _job() if sys.platform == "win32" else None

    def hold(self, process: "subprocess.Popen[bytes]") -> None:
        if sys.platform == "win32" and self._job:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            kernel.AssignProcessToJobObject(self._job, int(process._handle))  # type: ignore[attr-defined]


def _job() -> Any:
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = (
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class Extended(ctypes.Structure):
        _fields_ = (
            ("Basic", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    job = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        return job
    return None
