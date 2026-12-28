"""How text gets into the Notepad of this Windows without being changed on the way. A look, and no test."""

import asyncio
import ctypes
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).parent))
from nexus.infrastructure.hands import windows as module
from nexus.infrastructure.hands.windows import WindowsHands
from nexus.infrastructure.hosts.base import Application
from nexus.infrastructure.hosts import current_host

user32 = module.user32
hands = WindowsHands()
T0 = time.monotonic()
SHORT = "Shopping list\n- milk\n- eggs é à ç\n"
LONG = "".join(f"{number}. The quick brown fox jumps over the lazy dog, œuf, خبز و حليب 🛒\n" for number in range(1, 13))


class Info(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("active", wintypes.HWND),
        ("focus", wintypes.HWND),
        ("capture", wintypes.HWND),
        ("menu", wintypes.HWND),
        ("move", wintypes.HWND),
        ("caret", wintypes.HWND),
        ("area", wintypes.RECT),
    )


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def focus() -> tuple[int, str]:
    info = Info()
    info.size = ctypes.sizeof(info)
    if not user32.GetGUIThreadInfo(0, ctypes.byref(info)):
        return 0, "no answer"
    name = ctypes.create_unicode_buffer(200)
    user32.GetClassNameW(wintypes.HWND(info.focus), name, 200)
    return info.focus or 0, name.value


def units(text: str):
    for unit in memoryview(text.encode("utf-16-le")).cast("H"):
        if unit == 0x0A:
            yield [module._key(0x0D), module._key(0x0D, flags=2)]
        else:
            yield [module._key(scan=unit, flags=4), module._key(scan=unit, flags=6)]


def typed(text: str, together: int, pause: float) -> None:
    pairs = list(units(text))
    for start in range(0, len(pairs), together):
        module._send([event for pair in pairs[start : start + together] for event in pair])
        if pause:
            time.sleep(pause)


def replaced(text: str) -> None:
    handle, _ = focus()
    result = ctypes.c_size_t()
    send = user32.SendMessageTimeoutW
    send(wintypes.HWND(handle), 0x00B1, 0, -1, 2, 3000, ctypes.byref(result))  # EM_SETSEL
    back = send(wintypes.HWND(handle), 0x00C2, 1, ctypes.c_wchar_p(text.replace("\n", "\r\n")), 2, 3000, ctypes.byref(result))
    say("   EM_REPLACESEL", back, ctypes.get_last_error())


def squeezed(text: str) -> str:
    return "".join(text.split())


def main_page(window: int):
    return next(one for one in hands.look(window) if one.long)


def holds(window: int) -> str:
    return main_page(window).value


async def main() -> None:
    host = current_host()
    for _ in range(4):
        front = user32.GetForegroundWindow()
        name = psutil.Process(module._process(front)).name()
        say("in front:", module._title(front), name)
        if name.casefold() not in {"wwahost.exe", "useroobebroker.exe"}:
            break
        psutil.Process(module._process(front)).kill()
        time.sleep(3)
    import subprocess

    new = sys.getwindowsversion().build >= 26200
    if new:
        asked = "Get-AppxPackage Microsoft.WindowsNotepad | ForEach-Object { $_.Name + ' ' + $_.Version + ' ' + $_.Architecture }"
        say(subprocess.run(["powershell.exe", "-NoProfile", "-Command", asked], capture_output=True, text=True).stdout.strip())
    family = "Microsoft.WindowsNotepad_8wekyb3d8bbwe"
    app = (
        Application("notepad", "Notepad", f"shell:AppsFolder\\{family}!App", "", family)
        if new
        else Application("notepad", "Notepad", "notepad.exe", "notepad.exe")
    )
    found = []
    for turn in range(10):
        await host.launch(app)
        for _ in range(30):
            time.sleep(0.4)
            found = [one for one in hands.windows() if one.app.casefold() == "notepad"]
            if found:
                break
        if found:
            break
        say("no window yet, turn", turn)
    window = found[0].id
    time.sleep(3)
    page = main_page(window)
    hands._front(window)
    hands._enter(page)
    say("the focus is in", focus())
    ways = [
        ("20 letters at once, 10 ms", lambda text: typed(text, 20, 0.010)),
        ("1 letter, no pause", lambda text: typed(text, 1, 0)),
        ("1 letter, 2 ms", lambda text: typed(text, 1, 0.002)),
        ("1 letter, 5 ms", lambda text: typed(text, 1, 0.005)),
        ("1 letter, 10 ms", lambda text: typed(text, 1, 0.010)),
        ("1 letter, 20 ms", lambda text: typed(text, 1, 0.020)),
        ("EM_REPLACESEL", replaced),
    ]
    for text in (SHORT, LONG):
        for turn in (1, 2):
            for name, way in ways:
                hands.keys(window, "ctrl+a")
                time.sleep(0.2)
                hands.keys(window, "delete")
                time.sleep(0.4)
                before = holds(window)
                began = time.monotonic()
                way(text)
                took = time.monotonic() - began
                now = ""
                for _ in range(20):
                    time.sleep(0.25)
                    last, now = now, holds(window)
                    if now and now == last:
                        break
                right = squeezed(now) == squeezed(text)
                say(f"{'RIGHT' if right else 'WRONG'}  {len(text)} letters, {name}: {took:.2f} s, empty before: {not before.strip()}", "" if right else repr(now[:90]))
    say("title:", hands.windows()[0])
    say("---------- in the middle: at the end of a text whose cursor is at the beginning")
    hands.keys(window, "ctrl+a")
    time.sleep(0.2)
    replaced("first line\nsecond line")
    time.sleep(0.5)
    hands.keys(window, "home")
    time.sleep(0.2)
    handle, _ = focus()
    result = ctypes.c_size_t()
    send = user32.SendMessageTimeoutW
    send(wintypes.HWND(handle), 0x000E, 0, 0, 2, 3000, ctypes.byref(result))
    say("WM_GETTEXTLENGTH", result.value)
    end = result.value
    send(wintypes.HWND(handle), 0x00B1, end, end, 2, 3000, ctypes.byref(result))
    send(wintypes.HWND(handle), 0x00C2, 1, ctypes.c_wchar_p("\r\nthird line"), 2, 3000, ctypes.byref(result))
    time.sleep(0.5)
    say(repr(holds(window)), hands.windows()[0])
    hands.keys(window, "ctrl+z")
    time.sleep(0.5)
    say("after ctrl+z:", repr(holds(window)))
    say("---------- the box to find something, which is no window of its own")
    hands.keys(window, "ctrl+f")
    time.sleep(1.5)
    say("the focus is in", focus())
    for one in hands.look(window):
        if one.role in {"edit", "combobox", "document"}:
            print("      ", one)
    for name, way in ways[:-1]:
        box = next((one for one in hands.look(window) if one.role == "edit" and not one.long), None)
        if box is None:
            say("no box")
            break
        hands._enter(box)
        hands.keys(window, "ctrl+a")
        time.sleep(0.2)
        began = time.monotonic()
        way("quick brown fox é ç 42")
        took = time.monotonic() - began
        time.sleep(0.7)
        box = next(one for one in hands.look(window) if one.role == "edit" and not one.long)
        say(f"{'RIGHT' if box.value == 'quick brown fox é ç 42' else 'WRONG'}  {name}: {took:.2f} s", repr(box.value))


try:
    asyncio.run(main())
except BaseException:
    import traceback

    traceback.print_exc()
finally:
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() == "notepad.exe":
            process.kill()
    sys.stdout.flush()
    os._exit(0)
