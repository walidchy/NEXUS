"""Installs the freshly built NEXUS on a Mac as a user would, starts it, and measures what it costs at rest.

    python scripts/macos/check_install.py desktop/src-tauri/target/release/bundle/dmg/NEXUS.dmg

It is for a computer that is made for this and thrown away: it writes into Applications and ends every NEXUS that runs.
What it saw is written beside where it was started: check-install.json, and a picture for each part.

With `--blind` nothing has to be seen of a page. The machines of GitHub with macOS 27 have pretend graphics with which
WebKit draws nothing but plain areas, in Safari as well. There the clicks alone say where the small window is.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import AppKit
import psutil
import Quartz

APPLICATION = Path("/Applications/NEXUS.app")
WINDOW, SERVICE = "NEXUS", "nexus-service"
DATA = Path.home() / "Library/Application Support/NEXUS"
HELD = Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskShift
SPACE, BACKSPACE = 49, 51


def run(*words: str) -> str:
    return subprocess.run(words, check=True, capture_output=True, text=True).stdout.strip()


def told(what: str) -> None:
    print(what, flush=True)


def picture(name: str) -> None:
    subprocess.run(["/usr/sbin/screencapture", "-x", f"check-{name}.png"], check=False)


def until(found: Callable[[], object], seconds: float, problem: str) -> object:
    ends = time.monotonic() + seconds
    while time.monotonic() < ends:
        if answer := found():
            return answer
        time.sleep(0.25)
    picture("problem")
    raise SystemExit(f"{problem}. Seen of NEXUS: {windows()}")


def named(name: str) -> list[psutil.Process]:
    return [process for process in psutil.process_iter(["name"]) if process.info["name"] == name]


def of_nexus() -> Iterator[psutil.Process]:
    """The window, the service and its helpers, and the pages: macOS starts those by itself, and nobody else has any here."""
    for process in psutil.process_iter(["name"]):
        if process.info["name"] in {WINDOW, SERVICE} or str(process.info["name"]).startswith("com.apple.WebKit"):
            yield process


def port() -> int:
    """Where the service listens. Anywhere but on this computer itself is a fault."""
    for service in named(SERVICE):
        for link in service.net_connections(kind="tcp"):
            if link.status == psutil.CONN_LISTEN:
                if link.laddr.ip != "127.0.0.1":
                    raise SystemExit(f"The service listens on {link.laddr.ip}")
                return int(link.laddr.port)
    return 0


def windows() -> list[dict[str, float]]:
    """What a person would call a window of NEXUS: on the screen, and larger than a button."""
    shown = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    return [
        {**one["kCGWindowBounds"], "Number": one["kCGWindowNumber"]}
        for one in Quartz.CGWindowListCopyWindowInfo(shown, Quartz.kCGNullWindowID)
        if one["kCGWindowOwnerName"] == WINDOW
        and min(one["kCGWindowBounds"]["Width"], one["kCGWindowBounds"]["Height"]) > 200
    ]


def drawn(window: dict[str, float]) -> bool:
    """Whether anything is to be seen in this window. The small one is there a moment before its page is."""
    picture = Quartz.CGWindowListCreateImage(
        Quartz.CGRectNull,
        Quartz.kCGWindowListOptionIncludingWindow,
        int(window["Number"]),
        Quartz.kCGWindowImageBoundsIgnoreFraming | Quartz.kCGWindowImageNominalResolution,
    )
    if picture is None:
        return False
    points = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(picture)))
    return any(points[3::4])  # how much each point covers


def click(window: dict[str, float], down: float) -> None:
    """In the middle of this window, so far down from its upper edge."""
    place = window["X"] + window["Width"] / 2, window["Y"] + window["Height"] * down
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        event = Quartz.CGEventCreateMouseEvent(None, kind, place, Quartz.kCGMouseButtonLeft)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.15)  # NEXUS looks where the mouse is sixteen times a second
    time.sleep(0.5)


def with_the_keyboard() -> str:
    """The program that gets what is typed now."""
    AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.1))
    return str(AppKit.NSWorkspace.sharedWorkspace().frontmostApplication().localizedName())


def press(key: int) -> None:
    for down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(None, key, down)
        Quartz.CGEventSetFlags(event, HELD)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.12)


def in_the_dock() -> bool:
    AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.1))
    kinds = [
        one.activationPolicy()
        for one in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
        if one.bundleIdentifier() == "com.walidchyboub.nexus"
    ]
    return AppKit.NSApplicationActivationPolicyRegular in kinds


def megabytes(processes: list[psutil.Process]) -> float:
    """What each of them takes for itself, as the Activity Monitor counts it, as far as macOS tells."""
    total = 0
    for process in processes:
        try:
            total += process.memory_info().rss
        except psutil.Error:
            continue
    return round(total / 2**20, 1)


def spent(processes: list[psutil.Process]) -> float:
    total = 0.0
    for process in processes:
        try:
            times = process.cpu_times()
            total += times.user + times.system
        except psutil.Error:
            continue
    return total


def install(image: Path) -> None:
    with tempfile.TemporaryDirectory() as inside:
        run("hdiutil", "attach", str(image), "-nobrowse", "-readonly", "-quiet", "-mountpoint", inside)
        try:
            if not (Path(inside) / "Applications").is_symlink():
                raise SystemExit("The image has no way to the folder Applications")
            if APPLICATION.exists():
                run("rm", "-rf", str(APPLICATION))
            run("ditto", f"{inside}/NEXUS.app", str(APPLICATION))
        finally:
            run("hdiutil", "detach", inside, "-quiet")
    run("codesign", "--verify", "--strict", "--verbose=2", str(APPLICATION))


def ends(why: str) -> None:
    until(lambda: not named(SERVICE), 15, f"The service outlived NEXUS, which {why}")


def main(image: Path, blind: bool) -> None:
    install(image)
    told(f"Installed from {image.name}, {image.stat().st_size / 2**20:.1f} MB")
    began = time.monotonic()
    run("open", str(APPLICATION))
    listens = until(port, 90, "The service never listened")
    ready = round(time.monotonic() - began, 1)
    told(f"Listening on 127.0.0.1:{listens} after {ready} s")
    until(windows, 30, "The window did not come")
    if not in_the_dock():
        raise SystemExit("NEXUS has a window, and no sign in the Dock")

    if not (DATA / "nexus.sqlite3").is_file():
        raise SystemExit("The data is not where it should be")
    if left := [file for kind in ("*.sqlite3", "*.log") for file in APPLICATION.rglob(kind)]:
        raise SystemExit(f"Data was written into the program: {left}")
    # The door is closed without the key.
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{listens}/api/state", timeout=10)
        raise SystemExit("The service answers without its key")
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise SystemExit(f"Expected 401, got {error.code}") from error

    time.sleep(45)
    picture("install")
    family = list(of_nexus())
    before = spent(family)
    time.sleep(20)
    measured = {
        "image_mb": round(image.stat().st_size / 2**20, 1),
        "installed_mb": round(int(run("du", "-sk", str(APPLICATION)).split()[0]) / 1024, 1),
        "ready_seconds": ready,
        "service_mb": megabytes(named(SERVICE)),
        "all_processes_mb": megabytes(family),
        "processor_percent_at_rest": round(100 * (spent(family) - before) / 20 / (os.cpu_count() or 1), 2),
        "processors": os.cpu_count(),
    }
    Path("check-install.json").write_text(json.dumps(measured, indent=2), encoding="utf-8")
    told(json.dumps(measured, indent=2))

    for window in named(WINDOW):
        window.kill()
    ends("was ended by force")
    told("The service ended with its window")

    # Started the way macOS starts it at login: in the bar at the top, without a window.
    run("open", "-a", str(APPLICATION), "--args", "--hidden")
    until(port, 90, "Started hidden, the service never listened")
    time.sleep(4)
    if windows() or in_the_dock():
        raise SystemExit("Started hidden, NEXUS opened a window or came into the Dock")
    told("Started hidden, the service listens, and there is no window and no sign in the Dock")

    # The emergency stop is a key that works over any application, with no window of NEXUS on the screen.
    packaged = APPLICATION / "Contents/Resources/service/nexus-service"
    log = Path(tempfile.mkdtemp()) / "audit.jsonl"

    def stops() -> int:
        run(str(packaged), "audit", "export", str(log))
        return log.read_text(encoding="utf-8").count('"emergency.stop"')

    already = stops()
    press(BACKSPACE)
    until(lambda: stops() > already, 20, "Option+Shift+Backspace did not reach the emergency stop")
    told("Option+Shift+Backspace, with no window of NEXUS on the screen, reached the emergency stop")

    # The small window over any application is mostly empty. What is empty of it lets the click through. Without a
    # microphone its page is only made when it is first asked for. From then on it is there at once: whoever presses the
    # keys wants to write.
    below = Path(tempfile.mkdtemp()) / "below.txt"
    below.write_text("A window that lies below.", encoding="utf-8")
    run("open", "-a", "TextEdit", str(below))
    until(lambda: with_the_keyboard() == "TextEdit", 30, "TextEdit did not come")
    time.sleep(2)
    for time_it, most in (("the first time", 4.0), ("the second time", 1.0)):
        began = time.monotonic()
        press(SPACE)
        until(lambda: windows() if blind else any(map(drawn, windows())), 20, "Nothing is seen of the small window")
        there = round(time.monotonic() - began, 1)
        told(f"The small window came {there} s after its keys, {time_it}")
        if there > most:
            raise SystemExit("That is too slow")
        time.sleep(3 if blind else 0.5)
        picture("overlay")
        [small] = windows()
        click(small, 0.95)
        if (whose := with_the_keyboard()) != WINDOW:
            raise SystemExit(f"A click on what is seen of the small window went to {whose}")
        click(small, 0.1)
        if (whose := with_the_keyboard()) != "TextEdit":
            raise SystemExit(f"The empty part of the small window keeps clicks from the program below: {whose}")
        press(SPACE)
        until(lambda: not windows(), 10, "The shortcut did not take the small window away again")
    for editor in named("TextEdit"):
        editor.kill()
    told("The small window comes and goes with Option+Shift+Space. It takes a click where it is seen, and no other one")

    # Opened once more it does not become a second NEXUS: it brings the window of the first one.
    for words in (["open", str(APPLICATION)], ["open", "-n", str(APPLICATION)]):
        run(*words)
        until(lambda: windows() and in_the_dock(), 25, "Opened once more, NEXUS did not bring its window")
        time.sleep(6)
        if len(named(WINDOW)) != 1 or len({one.ppid() for one in named(SERVICE)}) != 1:
            raise SystemExit("A second NEXUS stayed open beside the first")
    told("Opened once more it brought its window, and nothing ran twice")

    subprocess.run(["osascript", "-e", f'tell application "{WINDOW}" to quit'], check=False)
    ends("was told to quit")
    told("Told to quit, all of it ended")


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--blind" in sys.argv[2:])
