"""What Notepad of this Windows shows to whoever reads its windows. A look, and no test."""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil

from nexus.infrastructure.hands import windows as module
from nexus.infrastructure.hands.windows import WindowsHands

user32 = module.user32
hands = WindowsHands()
T0 = time.monotonic()


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def tops(only: set[int] | None = None) -> list[tuple[int, str, str, int, int, bool, str]]:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle: int, _: int) -> bool:
        if not user32.IsWindowVisible(handle):
            return True
        name, title = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200)
        user32.GetClassNameW(handle, name, 200)
        user32.GetWindowTextW(handle, title, 200)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if only and pid.value not in only:
            return True
        try:
            who = psutil.Process(pid.value).name()
        except psutil.Error:
            who = "?"
        found.append((handle, name.value, title.value, user32.GetWindow(handle, 4) or 0, pid.value, bool(user32.IsWindowEnabled(handle)), who))
        return True

    user32.EnumWindows(visit, 0)
    return found


def show_tops(why: str, only: set[int] | None = None) -> None:
    say(f"-- windows, {why}; in front: {user32.GetForegroundWindow()}")
    for row in tops(only):
        print("      ", row)


PATTERNS = {10000: "Invoke", 10002: "Value", 10005: "Expand", 10010: "SelectItem", 10014: "Text", 10015: "Toggle", 10009: "Window", 10018: "Legacy", 10024: "Text2"}


def dump(handle: int, why: str, limit: int = 160) -> None:
    say(f"-- tree of {handle}, {why}")

    def work() -> list[str]:
        automation, types = hands._automation.client, hands._automation.types
        walker = automation.ControlViewWalker
        lines: list[str] = []

        def visit(element: object, depth: int) -> None:
            if len(lines) >= limit or depth > 14:
                return
            area = element.CurrentBoundingRectangle
            can = []
            for id, name in PATTERNS.items():
                try:
                    if element.GetCurrentPattern(id):
                        can.append(name)
                except Exception:
                    pass
            value = ""
            if "Value" in can:
                try:
                    value = element.GetCurrentPattern(10002).QueryInterface(types.IUIAutomationValuePattern).CurrentValue
                except Exception as error:
                    value = f"!{error}"
            lines.append(
                f"{'  ' * depth}{element.CurrentLocalizedControlType}({element.CurrentControlType}) “{element.CurrentName}” id={element.CurrentAutomationId!r} "
                f"class={element.CurrentClassName!r} {'off ' if element.CurrentIsOffscreen else ''}{'' if element.CurrentIsEnabled else 'disabled '}"
                f"[{area.left},{area.top},{area.right - area.left}x{area.bottom - area.top}] {','.join(can)} value={value[:60]!r}"
            )
            child = walker.GetFirstChildElement(element)
            while child:
                visit(child, depth + 1)
                child = walker.GetNextSiblingElement(child)

        visit(automation.ElementFromHandle(handle), 0)
        return lines

    began = time.monotonic()
    try:
        for line in hands._automation(work):
            print("      ", line)
    except Exception as error:
        say("the tree could not be read:", repr(error))
    say(f"   read in {time.monotonic() - began:.2f} s")


def controls(handle: int, why: str) -> None:
    began = time.monotonic()
    try:
        found = hands.controls(handle)
    except Exception as error:
        say("controls:", repr(error))
        return
    say(f"-- controls as NEXUS reads them, {why}: {len(found)} in {time.monotonic() - began:.2f} s")
    for one in found[:70]:
        print("      ", one)


def wait_for(what: str, look, patience: float = 20.0):
    began = time.monotonic()
    while time.monotonic() - began < patience:
        if found := look():
            say(f"{what} after {time.monotonic() - began:.1f} s")
            return found
        time.sleep(0.2)
    say(f"NO {what} in {patience:.0f} s")
    return None


def main() -> None:
    from nexus.infrastructure.hosts import current_host

    host = current_host()
    apps = host.applications()
    say(len(apps), "applications")
    for app in apps:
        print("      ", app.id, "|", app.name, "|", app.file, "|", app.package)
    show_tops("before")
    say("where notepad", subprocess.run(["where", "notepad"], capture_output=True, text=True).stdout)
    started = subprocess.Popen(["notepad.exe"])
    say("started", started.pid)
    found = wait_for("a window of notepad", lambda: [row for row in tops() if "notepad" in row[6].lower()])
    show_tops("after the start")
    if not found:
        return
    main_window, pids = found[0][0], {found[0][4]}
    time.sleep(1.0)
    controls(main_window, "Notepad, empty")
    dump(main_window, "Notepad, empty")
    for one in hands.windows():
        print("       seen by NEXUS:", one)

    say("typing")
    hands.show(main_window, "focus")
    hands.write(main_window, "Shopping list\nmilk\neggs\nbread", None)
    time.sleep(0.5)
    dump(main_window, "Notepad, written", 12)

    say("the File menu, pressed")
    menu = next((one for one in hands.controls(main_window) if one.name == "File"), None)
    say(menu)
    if menu:
        hands.press(main_window, menu)
        time.sleep(0.8)
        show_tops("with the menu open", pids)
        controls(main_window, "with the menu open")
        dump(main_window, "with the menu open", 60)
        for row in tops(pids):
            if row[1] == "#32768":
                dump(row[0], "the menu itself", 40)
        hands.keys(main_window, "esc")
        time.sleep(0.3)
        hands.keys(main_window, "esc")
        time.sleep(0.3)

    for turn in (1, 2):
        say("ctrl+s, turn", turn)
        hands.keys(main_window, "ctrl+s")
        dialog = wait_for("the dialog", lambda: [row for row in tops(pids) if row[3]], 10)
        show_tops("with the dialog", pids)
        say("last active popup", user32.GetLastActivePopup(main_window), "enabled popup", user32.GetWindow(main_window, 6), "main enabled", bool(user32.IsWindowEnabled(main_window)))
        if not dialog:
            return
        time.sleep(1.0)
        handle = user32.GetLastActivePopup(main_window)
        controls(handle, "the dialog")
        dump(handle, "the dialog", 220)
        target = Path.home() / "Desktop" / "shopping.txt"
        say("the file", target, target.exists())
        field = next((one for one in hands.controls(handle) if one.role == "edit" and "ile name" in one.name), None)
        say("the field", field)
        if field:
            user32.SetForegroundWindow(handle)
            element = hands._automation.elements[field.id]
            hands._automation(element.SetFocus)
            time.sleep(0.2)
            module._send([module._key(0x11), module._key(0x41), module._key(0x41, flags=2), module._key(0x11, flags=2)])
            hands.write(handle, str(target), None) if user32.GetForegroundWindow() == handle else say("the dialog is not in front:", user32.GetForegroundWindow())
            time.sleep(0.5)
            controls(handle, "after the name")
            save = next((one for one in hands.controls(handle) if one.role == "button" and one.name.strip("&") == "Save"), None)
            say("save", save)
            if save:
                hands.press(handle, save)
                time.sleep(1.5)
                show_tops("after Save", pids)
                say("the file", target.exists(), target.read_bytes()[:80] if target.exists() else "")
                if turn == 1:
                    hands.write(main_window, "\nbutter", None)
                    time.sleep(0.3)
                    say("title now", [row[2] for row in tops(pids)])
                    hands.keys(main_window, "ctrl+s")
                    time.sleep(1)
                    show_tops("after ctrl+s on a file that has a name", pids)
                    say("the file", target.read_bytes()[:80] if target.exists() else "")
                    # Once more under the same name, to see the question about writing over it.
                    module._send([module._key(0x11), module._key(0x10), module._key(0x53), module._key(0x53, flags=2), module._key(0x10, flags=2), module._key(0x11, flags=2)])
                    if wait_for("save as", lambda: [row for row in tops(pids) if row[3]], 6):
                        time.sleep(0.8)
                        handle = user32.GetLastActivePopup(main_window)
                        field = next((one for one in hands.controls(handle) if one.role == "edit" and "ile name" in one.name), None)
                        say("the field", field)
                        save = next((one for one in hands.controls(handle) if one.role == "button" and one.name.strip("&") == "Save"), None)
                        if save:
                            hands.press(handle, save)
                            time.sleep(1.2)
                            show_tops("after Save over a file", pids)
                            handle = user32.GetLastActivePopup(main_window)
                            controls(handle, "the question")
                            dump(handle, "the question", 40)
                    return


try:
    main()
finally:
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() == "notepad.exe":
            process.kill()
    sys.stdout.flush()
    os._exit(0)
