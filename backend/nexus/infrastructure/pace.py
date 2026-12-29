"""How fast Windows lets NEXUS work.

The service has no window, and Windows counts a program without one among those that work in the background: on battery it
keeps them on the slow cores of a processor that has two kinds, at the lowest speed ("Quality of Service" in the
documentation of Windows). To read a sentence or to say one then takes several times as long, while the processor looks
idle. So while somebody waits for an answer, NEXUS asks for the speed of a program that is in front. At rest it leaves the
choice to Windows. The engine that runs a language model does the same for itself.
"""

import ctypes
import logging
import sys

log = logging.getLogger(__name__)
_POWER_THROTTLING, _VERSION, _EXECUTION_SPEED = 4, 1, 0x1


class _State(ctypes.Structure):
    """`PROCESS_POWER_THROTTLING_STATE`: which brakes the program decides about, and which of those are on."""

    _fields_ = (("version", ctypes.c_uint32), ("decided", ctypes.c_uint32), ("on", ctypes.c_uint32))


def hurry(fast: bool) -> bool | None:
    """`fast` while somebody waits. Says whether Windows took it, and nothing on another system."""
    if sys.platform != "win32":
        return None
    state = _State(_VERSION, _EXECUTION_SPEED if fast else 0, 0)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.SetProcessInformation.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    taken = kernel.SetProcessInformation(
        ctypes.c_void_p(-1), _POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
    )
    if not taken:
        log.info("Windows keeps the speed of NEXUS to itself (%s)", ctypes.get_last_error())
    return bool(taken)


def hurries() -> bool | None:
    """Whether Windows holds NEXUS for a program that is in front. For a test, and for the report."""
    if sys.platform != "win32":
        return None
    state = _State(_VERSION, 0, 0)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetProcessInformation.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    if not kernel.GetProcessInformation(
        ctypes.c_void_p(-1), _POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
    ):
        return None
    return bool(state.decided & _EXECUTION_SPEED) and not state.on & _EXECUTION_SPEED
