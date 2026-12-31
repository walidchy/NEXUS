"""Which window is in front after NEXUS opened something, while somebody works in another program.

The user is another process that clicks into their window and types. NEXUS is this one, which has no window and no input."""
import asyncio
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from nexus.infrastructure.hands import current_hands
from nexus.infrastructure.hosts.windows import WindowsHost

user32 = ctypes.WinDLL("user32", use_last_error=True)
hands, host, HERE = current_hands(), WindowsHost(), Path("look-out").resolve()

FORM = """
import tkinter
root = tkinter.Tk(); root.title("The work of the user"); root.geometry("900x500+80+80")
box = tkinter.Text(root); box.pack(fill="both", expand=True); box.focus_set(); root.mainloop()
"""
USER = """
import ctypes, time
from ctypes import wintypes
user32 = ctypes.WinDLL("user32")
window = user32.FindWindowW(None, "The work of the user")
place = wintypes.RECT(); user32.GetWindowRect(window, ctypes.byref(place))
user32.SetWindowPos(window, -1, 0, 0, 0, 0, 3); user32.SetWindowPos(window, -2, 0, 0, 0, 0, 3)
user32.SetCursorPos((place.left + place.right) // 2, (place.top + place.bottom) // 2)
time.sleep(0.1)
for flags in (2, 4):
    user32.mouse_event(flags, 0, 0, 0, 0)
time.sleep(0.3)
for letter in "ABC":
    user32.keybd_event(ord(letter), 0, 0, 0); user32.keybd_event(ord(letter), 0, 2, 0); time.sleep(0.05)
"""


def title(window: int) -> str:
    text = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(window, text, 300)
    return text.value


def front() -> str:
    return title(user32.GetForegroundWindow())


def nothing() -> str:
    return ""


def allow() -> str:
    return f"allowed {user32.AllowSetForegroundWindow(0xFFFFFFFF)}"


def nudged() -> str:
    from nexus.infrastructure.hands.windows import _mouse, _send

    _send([_mouse(0x0001)])
    return allow()


async def folder() -> None:
    await host.open_path(HERE / f"folder {int(time.time())}")


async def text() -> None:
    await host.open_path(HERE / "words.txt")


async def program(name: str) -> None:
    found = next((app for app in host.applications() if name in app.name.casefold()), None)
    print("      ", name, "is", found and found.path)
    if found:
        await host.launch(found)


async def page() -> None:
    await host.open_address("https://example.com/?" + str(int(time.time())), None)


def windows() -> list:
    return [window for window in hands.windows()]


def main() -> None:
    HERE.mkdir(exist_ok=True)
    (HERE / "words.txt").write_text("some words", encoding="utf-8")
    lock = wintypes.DWORD()
    user32.SystemParametersInfoW(0x2000, 0, ctypes.byref(lock), 0)
    print("milliseconds for which Windows keeps others in the background:", lock.value)
    form = subprocess.Popen([sys.executable, "-c", FORM])
    time.sleep(3)
    things = {
        "a folder": folder,
        "a file of text": text,
        "Calculator": lambda: program("calculator"),
        "Paint": lambda: program("paint"),
        "a page": page,
        "one more page": page,
    }
    for way in (nothing, allow, nudged):
        print(f"==== {way.__name__}")
        for name, opens in things.items():
            for folder_of_this in [HERE / f"folder {int(time.time()) + more}" for more in range(3)]:
                folder_of_this.mkdir(exist_ok=True)
            subprocess.run([sys.executable, "-c", USER], check=False)
            time.sleep(0.5)
            was, before = front(), {window.id for window in windows()}
            said = way()
            began, seen, new = time.monotonic(), [], None
            asyncio.run(opens())
            while time.monotonic() - began < 7:
                now = front()
                if not seen or seen[-1][1] != now:
                    seen.append((round(time.monotonic() - began, 1), now))
                new = next((window for window in windows() if window.id not in before), new)
                time.sleep(0.1)
            verdict = "IN FRONT" if front() != "The work of the user" else "BEHIND"
            print(f"  {name:16} {verdict:9} {said:10} was {was!r}; then {seen}; new window: {new and new.title!r}")
            if new and "page" not in name:
                user32.PostMessageW(new.id, 0x0010, 0, 0)
                time.sleep(1)
    form.kill()


main()
