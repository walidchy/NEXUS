"""What Notepad of this Windows shows to NEXUS, and whether one can work in it. A look, and no test."""

import asyncio
import ctypes
import os
import platform
import sys
import time
from pathlib import Path

import psutil

from nexus.infrastructure.hands import windows as module
from nexus.infrastructure.hands.windows import WindowsHands
from nexus.infrastructure.hosts import current_host
from nexus.tools.window import view

hands = WindowsHands()
T0 = time.monotonic()
pictures = Path("pictures")
pictures.mkdir(exist_ok=True)


def say(*what: object) -> None:
    print(f"{time.monotonic() - T0:6.1f} s ", *what, flush=True)


def picture(name: str) -> None:
    try:
        from PIL import ImageGrab

        ImageGrab.grab().save(pictures / f"{name}.png")
    except Exception as error:
        say("no picture:", repr(error))


def see(home: int, why: str, whole: bool = False):
    window = hands.active(home)
    began = time.monotonic()
    seen = hands.look(window.id)
    listed = view.in_numbers(seen)
    say(f"-- {why}: {window} · {len(seen)} controls in {time.monotonic() - began:.2f} s, {len(listed)} with a number")
    if whole:
        for one in seen:
            print("      ", one)
    print("       | " + view.written(window, "Notepad", seen, listed, 600).replace("\n", "\n       | "), flush=True)
    picture(why.replace(" ", "-").replace(",", ""))
    return window, seen, listed


def notepads() -> list:
    return [one for one in hands.windows() if one.app.casefold() == "notepad"]


def wait_for_notepad():
    began = time.monotonic()
    while time.monotonic() - began < 30:
        if found := notepads():
            say(f"a window after {time.monotonic() - began:.1f} s", found)
            return found[0]
        time.sleep(0.2)
    say("NO window of Notepad; there are", hands.windows())
    picture("nothing")
    return None


def clear_the_screen() -> None:
    """A machine that was made a minute ago still asks its first questions, over everything. It is thrown away afterwards."""
    for _ in range(4):
        front = module.user32.GetForegroundWindow()
        who = module._process(front)
        try:
            name = psutil.Process(who).name()
        except psutil.Error:
            name = "?"
        say("in front:", front, module._title(front), name)
        if name.casefold() in {"searchhost.exe", "startmenuexperiencehost.exe"}:
            break
        if name.casefold() not in {"wwahost.exe", "useroobebroker.exe", "cloudexperiencehostbroker.exe", "applicationframehost.exe"}:
            break
        psutil.Process(who).kill()
        time.sleep(3)
    say("windows:", hands.windows())
    picture("the screen")


async def main() -> None:
    say(platform.platform(), platform.machine(), sys.getwindowsversion())
    clear_the_screen()
    host = current_host()
    apps = [app for app in host.applications() if "notepad" in f"{app.name} {app.file}".casefold()]
    for app in apps:
        say(app)
    if not apps:
        return
    for turn in ("first", "second"):
        say("=========== open it, the", turn, "time")
        await host.launch(apps[0])
        found = wait_for_notepad()
        if not found:
            return
        time.sleep(2.5)
        window, seen, listed = see(found.id, f"opened {turn}", whole=True)
        page = next((one for one in listed if one.long), None)
        say("the page:", page)
        if page is None:
            return
        began = time.monotonic()
        hands.write(found.id, f"Shopping list {turn}\n- milk\n- eggs é à ç", page)
        say(f"written in {time.monotonic() - began:.2f} s")
        time.sleep(0.8)
        window, seen, listed = see(found.id, f"written {turn}")
        if turn == "first":
            say("----------- save it")
            hands.keys(found.id, "ctrl+s")
            for _ in range(40):
                time.sleep(0.25)
                if hands.active(found.id).id != found.id:
                    break
            time.sleep(1.0)
            window, seen, listed = see(found.id, "the dialog", whole=True)
            target = Path.home() / "Desktop" / "shopping list.txt"
            target.parent.mkdir(exist_ok=True)
            field = next((one for one in listed if one.key in view.FILE_FIELD), None)
            say("the field:", field)
            if field is None:
                return
            hands.fill(window.id, str(target), field)
            time.sleep(0.5)
            window, seen, listed = see(found.id, "the name is in")
            button = next((one for one in listed if one.role == "button" and one.label == "Save"), None)
            say("the button:", button)
            if button:
                hands.press(window.id, button)
            time.sleep(1.5)
            window, seen, listed = see(found.id, "saved")
            say("the file:", target.is_file(), target.read_bytes()[:80] if target.is_file() else "")
            say("----------- ctrl+n")
            hands.keys(found.id, "ctrl+n")
            time.sleep(1.5)
            say("windows:", hands.windows())
            see(hands.windows()[0].id if not notepads() else notepads()[0].id, "after ctrl+n")
        say("----------- close the window, with something that is not saved" if turn == "second" else "----------- close the window")
        for one in notepads():
            hands.close(one.id)
        time.sleep(2.0)
        left = notepads()
        say("left:", left)
        if left:
            see(left[0].id, f"closing {turn}", whole=True)
            hands.keys(left[0].id, "esc")
            time.sleep(0.5)
            for process in psutil.process_iter(["name"]):
                if (process.info["name"] or "").casefold() == "notepad.exe":
                    process.kill()
            time.sleep(1.0)
    say("=========== open it a third time: what is in it?")
    await host.launch(apps[0])
    found = wait_for_notepad()
    if found:
        time.sleep(2.5)
        see(found.id, "opened third", whole=True)


try:
    asyncio.run(main())
except BaseException as error:
    import traceback

    traceback.print_exc()
    picture("the-end")
finally:
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() == "notepad.exe":
            process.kill()
    sys.stdout.flush()
    os._exit(0)
