"""The settings of the Notepad of Windows 11, as NEXUS reads and changes them. A look, and no test."""

import asyncio
import os
import sys
import time
from pathlib import Path

import psutil

from nexus.infrastructure.hands.windows import WindowsHands
from nexus.infrastructure.hosts import current_host
from nexus.infrastructure.hosts.base import Application
from nexus.tools.window import view

hands = WindowsHands()
T0 = time.monotonic()
pictures = Path("pictures")
pictures.mkdir(exist_ok=True)


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def see(home: int, why: str, whole: bool = True):
    window = hands.active(home)
    seen = hands.look(window.id)
    listed = view.in_numbers(seen)
    say(f"-- {why}: {window} · {len(seen)} controls, {len(listed)} with a number")
    if whole:
        for one in seen:
            print("      ", one)
    print("       | " + view.written(window, "Notepad", seen, listed, 900).replace("\n", "\n       | "), flush=True)
    from PIL import ImageGrab

    ImageGrab.grab().save(pictures / f"{why.replace(' ', '-')}.png")
    return listed


async def main() -> None:
    family = "Microsoft.WindowsNotepad_8wekyb3d8bbwe"
    await current_host().launch(Application("notepad", "Notepad", f"shell:AppsFolder\\{family}!App", "", family))
    found = []
    for _ in range(100):
        time.sleep(0.4)
        found = [one for one in hands.windows() if one.app.casefold() == "notepad"]
        if found:
            break
    window = found[0].id
    time.sleep(3)
    listed = see(window, "opened", False)
    hands.press(window, next(one for one in listed if one.name == "Settings"))
    time.sleep(2)
    listed = see(window, "settings")
    for name in ("Spell check", "Autocorrect", "Word wrap", "Recent Files", "Formatting"):
        one = next((one for one in listed if name.casefold() in one.name.casefold() and one.role in {"checkbox", "button", "radio"}), None)
        say(name, one)
        if one:
            hands.press(window, one)
            time.sleep(1)
            listed = see(window, f"after {name}", False)
    for one in [one for one in listed if one.role == "combobox"][:2]:
        say("a list:", one)
        hands.press(window, one)
        time.sleep(1)
        see(window, f"list {one.id}")
        hands.keys(window, "esc")
        time.sleep(0.5)
    fresh = [one for one in hands.look(window) if one.role == "combobox"]
    if fresh:
        say("fill", fresh[0])
        hands.fill(window, "Arial" if "ont" in fresh[0].name else "Dark", fresh[0])
        time.sleep(1)
        say("now", [one for one in hands.look(window) if one.role == "combobox"][0])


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
