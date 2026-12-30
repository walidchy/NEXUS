"""Gives the screen of this machine a size and a scale like that of a laptop: `scale.py 1920 1080 150`."""
import ctypes
import sys
from ctypes import wintypes

user32, shcore = ctypes.WinDLL("user32"), ctypes.WinDLL("shcore")
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
STEPS = [100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500]


class Mode(ctypes.Structure):
    _fields_ = [
        ("name", wintypes.WCHAR * 32), ("version", wintypes.WORD), ("driver", wintypes.WORD), ("size", wintypes.WORD), ("extra", wintypes.WORD),
        ("fields", wintypes.DWORD), ("x", wintypes.LONG), ("y", wintypes.LONG), ("orientation", wintypes.DWORD), ("fixed", wintypes.DWORD),
        ("color", ctypes.c_short), ("duplex", ctypes.c_short), ("resolution", ctypes.c_short), ("option", ctypes.c_short), ("collate", ctypes.c_short),
        ("form", wintypes.WCHAR * 32), ("pixels", wintypes.WORD), ("bits", wintypes.DWORD), ("width", wintypes.DWORD), ("height", wintypes.DWORD),
        ("flags", wintypes.DWORD), ("frequency", wintypes.DWORD), ("rest", wintypes.DWORD * 8),
    ]


class Header(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int32), ("size", ctypes.c_uint32), ("low", wintypes.DWORD), ("high", wintypes.LONG), ("id", ctypes.c_uint32)]


class Get(ctypes.Structure):
    _fields_ = [("header", Header), ("least", ctypes.c_int32), ("now", ctypes.c_int32), ("most", ctypes.c_int32)]


class Set(ctypes.Structure):
    _fields_ = [("header", Header), ("scale", ctypes.c_int32)]


def modes() -> list[tuple[int, int]]:
    found, mode, number = set(), Mode(), 0
    mode.size = ctypes.sizeof(Mode)
    while user32.EnumDisplaySettingsW(None, number, ctypes.byref(mode)):
        found.add((mode.width, mode.height))
        number += 1
    return sorted(found)


def resize(width: int, height: int) -> None:
    mode = Mode()
    mode.size = ctypes.sizeof(Mode)
    user32.EnumDisplaySettingsW(None, -1, ctypes.byref(mode))
    mode.width, mode.height, mode.fields = width, height, 0x80000 | 0x100000
    print("resize:", user32.ChangeDisplaySettingsW(ctypes.byref(mode), 1))


def rescale(percent: int) -> None:
    paths, kinds = ctypes.c_uint32(), ctypes.c_uint32()
    print("sizes:", user32.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(kinds)), paths.value, kinds.value)
    path, kind = (ctypes.c_byte * (72 * paths.value))(), (ctypes.c_byte * (64 * kinds.value))()
    print("query:", user32.QueryDisplayConfig(2, ctypes.byref(paths), path, ctypes.byref(kinds), kind, None))
    low, high, source = ctypes.cast(path, ctypes.POINTER(ctypes.c_uint32))[0], ctypes.cast(path, ctypes.POINTER(ctypes.c_int32))[1], ctypes.cast(path, ctypes.POINTER(ctypes.c_uint32))[2]
    asked = Get(Header(-3, ctypes.sizeof(Get), low, high, source))
    print("get:", user32.DisplayConfigGetDeviceInfo(ctypes.byref(asked)), asked.least, asked.now, asked.most)
    recommended = -asked.least
    print("now", STEPS[recommended + asked.now], "of", STEPS[recommended + asked.least], "to", STEPS[recommended + asked.most])
    wanted = Set(Header(-4, ctypes.sizeof(Set), low, high, source), STEPS.index(percent) - recommended)
    print("set:", user32.DisplayConfigSetDeviceInfo(ctypes.byref(wanted)))


print("modes:", modes())
width, height, percent = map(int, sys.argv[1:4])
resize(width, height)
rescale(percent)
x, y = wintypes.UINT(), wintypes.UINT()
monitor = user32.MonitorFromWindow(user32.GetDesktopWindow(), 1)
shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(x), ctypes.byref(y))
print(f"the screen is {user32.GetSystemMetrics(0)} by {user32.GetSystemMetrics(1)} points at {x.value * 100 // 96} %")
