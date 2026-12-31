"""What lies on the screen of this Windows, and who has started it. A trial, not a part of NEXUS."""

import ctypes
import sys
from ctypes import wintypes

import psutil
from PIL import ImageGrab

user32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
word = sys.argv[1]
ImageGrab.grab().save(f"look-{word}.png")


def told(window: int) -> str:
    title, kind, place, hidden, pid = (
        ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200), wintypes.RECT(), wintypes.DWORD(), wintypes.DWORD()
    )
    user32.GetWindowTextW(window, title, 200)
    user32.GetClassNameW(window, kind, 200)
    user32.GetWindowRect(window, ctypes.byref(place))
    dwm.DwmGetWindowAttribute(window, 14, ctypes.byref(hidden), 4)
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    try:
        name = psutil.Process(pid.value).name()
    except psutil.Error:
        name = "?"
    return f"{window} {name} {title.value!r} {kind.value} {place.left},{place.top},{place.right},{place.bottom} cloaked={hidden.value}"


print("front:", told(user32.GetForegroundWindow()))


@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def each(window: int, _: int) -> bool:
    if user32.IsWindowVisible(window):
        print("  ", told(window))
    return True


user32.EnumWindows(each, 0)
for one in psutil.process_iter(["name", "pid", "cmdline"]):
    if (one.info["name"] or "").casefold() in {"wsl.exe", "windowsterminal.exe", "openconsole.exe", "startmenuexperiencehost.exe", "wslinstaller.exe", "wslservice.exe"}:
        try:
            above = [f"{who.name()} {' '.join(who.cmdline())[:120]}" for who in one.parents()]
        except psutil.Error as error:
            above = [repr(error)]
        print("runs:", one.info["name"], one.info["pid"], one.info["cmdline"], "started by", above)
