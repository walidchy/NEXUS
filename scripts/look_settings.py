"""What is further down in the settings of the Notepad of Windows 11, and its lists. A look, and no test."""

import asyncio
import os
import sys
import time
from pathlib import Path

import psutil

from nexus.infrastructure.hands import windows as module
from nexus.infrastructure.hands.windows import WindowsHands
from nexus.infrastructure.hosts import current_host
from nexus.infrastructure.hosts.base import Application

hands = WindowsHands()
T0 = time.monotonic()
pictures = Path("pictures")
pictures.mkdir(exist_ok=True)
PATTERNS = {10000: "Invoke", 10002: "Value", 10005: "Expand", 10001: "Selection", 10010: "SelectItem", 10015: "Toggle", 10017: "ScrollItem", 10004: "Scroll"}


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def picture(name: str) -> None:
    from PIL import ImageGrab

    ImageGrab.grab().save(pictures / f"{name}.png")


def every(window: int, why: str) -> None:
    """The whole tree, with what is out of sight."""

    def work() -> list[str]:
        automation = hands._automation.client
        walker, lines = automation.ControlViewWalker, []

        def visit(element, depth: int) -> None:
            if len(lines) > 260:
                return
            area, can = element.CurrentBoundingRectangle, []
            for id, name in PATTERNS.items():
                try:
                    if element.GetCurrentPattern(id):
                        can.append(name)
                except Exception:
                    pass
            lines.append(
                f"{'  ' * depth}{element.CurrentControlType} “{(element.CurrentName or '')[:70]}” id={element.CurrentAutomationId!r} {'OFF ' if element.CurrentIsOffscreen else ''}"
                f"[{area.left},{area.top},{area.right - area.left}x{area.bottom - area.top}] {','.join(can)}"
            )
            child = walker.GetFirstChildElement(element)
            while child:
                visit(child, depth + 1)
                child = walker.GetNextSiblingElement(child)

        visit(automation.ElementFromHandle(window), 0)
        return lines

    say("-- the whole tree,", why)
    for line in hands._automation(work):
        print("      ", line)


def chosen(control) -> list[str]:
    def work() -> list[str]:
        types = hands._automation.types
        element = hands._automation.elements[control.id]
        found = element.GetCurrentPattern(10001).QueryInterface(types.IUIAutomationSelectionPattern).GetCurrentSelection()
        return [found.GetElement(index).CurrentName for index in range(found.Length)]

    return hands._automation(work)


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
    hands.press(window, next(one for one in hands.look(window) if one.name == "Settings"))
    time.sleep(2)
    every(window, "the settings")
    picture("settings")
    lists = [one for one in hands.look(window) if one.role == "combobox"]
    for one in lists[:1]:
        say("a list", one)
        try:
            say("   stands at", chosen(one))
        except Exception as error:
            say("   does not say:", repr(error))
        hands.press(window, one)
        time.sleep(1)
        picture("list")
        for other in hands.look(window):
            if other.role in {"listitem", "combobox"}:
                print("      ", other)
        entry = next((other for other in hands.look(window) if other.role == "listitem" and not other.state), None)
        say("   an entry", entry)
        if entry:
            hands.press(window, entry)
            time.sleep(1)
            fresh = next(other for other in hands.look(window) if other.role == "combobox")
            say("   now", fresh, chosen(fresh))
            before = "tab" if "window" in entry.name else "window"
            hands.fill(window, f"Open in a new {before}", fresh)
            time.sleep(1)
            fresh = next(other for other in hands.look(window) if other.role == "combobox")
            say("   after fill", fresh, chosen(fresh))
    say("the keys: pagedown")
    hands.keys(window, "pagedown")
    time.sleep(1)
    picture("down")
    for one in hands.look(window):
        if one.role != "text":
            print("      ", one)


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
