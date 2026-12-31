"""Uses the installed NEXUS on a Mac as a person would, with the hands of NEXUS itself. It prints everything, and stops at nothing.

It is for a computer that is made for this and thrown away: it answers the questions of macOS there with yes.
"""
import faulthandler, json, os, subprocess, sys, time, traceback
from pathlib import Path

faulthandler.dump_traceback_later(120, repeat=True)
sys.path.insert(0, "backend")
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)

import AppKit, psutil, Quartz
from nexus.infrastructure.hands.macos import MacHands
from nexus.infrastructure.hands.base import CLICKABLE, WRITABLE, find_control

APPLICATION, NAME = "/Applications/NEXUS.app", "com.walidchyboub.nexus"
hands = MacHands()

def step(name):
    def run(work):
        began = time.monotonic()
        try:
            print(f"\n=== {name}", flush=True); said = work()
            print(f"    -> {said!r}  ({time.monotonic() - began:.2f} s)", flush=True)
        except (Exception, SystemExit) as error:
            print(f"    !! {type(error).__name__}: {error}  ({time.monotonic() - began:.2f} s)", flush=True); traceback.print_exc()
    return run

number = 0
def shot(name):
    global number
    number += 1
    subprocess.run(["screencapture", "-x", str(OUT / f"{number:02}-{name}.png")])

def quartz(most=14):
    seen = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)
    for one in seen[:most]:
        at = one["kCGWindowBounds"]
        print("      Q", one["kCGWindowNumber"], one["kCGWindowOwnerName"], repr(one.get("kCGWindowName")), one["kCGWindowLayer"], (int(at["X"]), int(at["Y"]), int(at["Width"]), int(at["Height"])))

def windows(): return [(w.id, w.app, w.title) for w in hands.windows()]
def nexus(least=0):
    for _ in range(80):
        found = [w for w in hands.windows() if w.app == "nexus"]
        if found: return found[0]
        time.sleep(0.25)
    raise RuntimeError(f"NEXUS has no window: {windows()}")

def told(controls, most=90):
    for c in controls[:most]:
        print("     ", c.id, c.role, repr(c.name[:90]), f"{c.left},{c.top} {c.width}x{c.height}", repr(c.value[:60]) if c.value else "", c.state, "beyond" if c.beyond else "", "off" if not c.enabled else "", c.key[:30])
    return len(controls)

def press(name, roles=CLICKABLE, after=1.0):
    w = nexus(); hands.press(w.id, find_control(hands.look(w.id), name, roles)); time.sleep(after)

def given(service, yes=2):
    """The answer of the user, as macOS keeps it."""
    base = "/Library/Application Support/com.apple.TCC/TCC.db"
    if service == "kTCCServiceMicrophone": base = str(Path.home()) + base
    words = f"INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, flags) VALUES ('{service}', '{NAME}', 0, {yes}, 4, 1, 0)"
    done = subprocess.run(["sudo", "sqlite3", base, words], capture_output=True, text=True)
    if service == "kTCCServiceAccessibility":
        subprocess.run(["sudo", "killall", "tccd"], capture_output=True)
        AppKit.NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_("com.apple.accessibility.api", None, None, True)
    return done.returncode, done.stderr.strip()

def answers():
    for base in ("/Library/Application Support/com.apple.TCC/TCC.db", str(Path.home()) + "/Library/Application Support/com.apple.TCC/TCC.db"):
        done = subprocess.run(["sudo", "sqlite3", base, f"SELECT service, client, auth_value, auth_reason FROM access WHERE client LIKE '%nexus%'"], capture_output=True, text=True)
        print("     ", base.split("/")[1], done.stdout.split(), done.stderr.strip())

@step("NEXUS begins for the first time")
def _():
    subprocess.run(["pkill", "-f", "NEXUS.app"]); time.sleep(3)
    data = Path.home() / "Library/Application Support/NEXUS"
    if data.exists(): data.rename(data.with_name(f"NEXUS before {int(time.time())}"))
    subprocess.run(["open", APPLICATION], check=True); w = nexus(); time.sleep(8); shot("name"); answers(); return w

@step("The first page is read")
def _(): return told(hands.look(nexus().id))

@step("A name, and Begin")
def _():
    w = nexus(); hands.fill(w.id, "Sara", find_control(hands.look(w.id), "Your name", WRITABLE)); press("Begin"); shot("trust"); return told(hands.look(w.id))

@step("How much it may do")
def _(): press("Continue", after=3); shot("asks"); quartz(); return told(hands.look(nexus().id))

@step("The microphone is asked for")
def _():
    w = nexus(); allow = [c for c in hands.look(w.id) if c.role == "button" and c.name == "Allow"]; print("    how many can be allowed:", len(allow))
    hands.press(w.id, allow[0]); time.sleep(3); shot("microphone"); quartz(); answers()

@step("The question of macOS about the microphone")
def _():
    print("   ", windows())
    for w in hands.windows():
        if w.app not in {"nexus", "finder"}: print("   ", w); told(hands.look(w.id), 30)

@step("It is answered with yes")
def _():
    asks = [one for one in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if one["kCGWindowOwnerName"] == "UserNotificationCenter"]
    if asks:
        at = asks[0]["kCGWindowBounds"]; hands._click((int(at["X"] + at["Width"] * 0.72), int(at["Y"] + at["Height"] - 31))); time.sleep(2.5); shot("microphone-yes"); answers()
        if not [one for one in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if one["kCGWindowOwnerName"] == "UserNotificationCenter"]: return "answered by a click"
    for w in hands.windows():
        for c in hands.look(w.id):
            if c.role == "button" and c.name in {"Allow", "OK"} and w.app != "nexus":
                print("    pressed:", w, c.name); hands.press(w.id, c); time.sleep(2); shot("microphone-yes"); answers(); return True
    print("    no such button; it is written down instead", given("kTCCServiceMicrophone")); time.sleep(3); shot("microphone-yes"); answers()

@step("Accessibility is asked for")
def _():
    w = nexus(); allow = [c for c in hands.look(w.id) if c.role == "button" and c.name == "Allow"]; print("    how many can be allowed:", len(allow))
    hands.press(w.id, allow[0]); time.sleep(4); shot("accessibility"); quartz(); answers()
    for one in hands.windows():
        if one.app not in {"nexus", "finder"}: print("   ", one); told(hands.look(one.id), 30)

@step("Accessibility is given, and the page sees it")
def _():
    print("   ", given("kTCCServiceAccessibility")); time.sleep(5); shot("accessibility-yes"); answers()
    return [c.name for c in hands.look(nexus().id) if "llow" in c.name]

@step("The screen is asked for")
def _():
    w = nexus(); allow = [c for c in hands.look(w.id) if c.role == "button" and c.name == "Allow"]; print("    how many can be allowed:", len(allow))
    hands.press(w.id, allow[-1]); time.sleep(4); shot("screen"); quartz(); answers()
    for one in hands.windows():
        if one.app not in {"nexus", "finder"}: print("   ", one); told(hands.look(one.id), 30)

@step("The screen is given, and the page sees it")
def _():
    print("   ", given("kTCCServiceScreenCapture")); time.sleep(6); shot("screen-yes"); answers()
    return [c.name for c in hands.look(nexus().id) if "llow" in c.name]

@step("Whatever macOS still asks is put away")
def _():
    for w in hands.windows():
        if w.app in {"nexus", "finder"}: continue
        for c in hands.look(w.id):
            if c.role == "button" and c.name in {"Deny", "Cancel", "Later", "Don’t Allow"}: print("    pressed:", w, c.name); hands.press(w.id, c); time.sleep(1); break
        else:
            print("    closed:", w); hands.close(w.id); time.sleep(1)
    quartz(); shot("cleared")

@step("Who thinks")
def _(): press("Continue", after=2); shot("mind"); return told(hands.look(nexus().id))

@step("The first screen")
def _(): press("Not now", after=4); shot("desk"); return told(hands.look(nexus().id))

@step("An order is written: open calculator")
def _():
    w = nexus(); field = next(c for c in hands.look(w.id) if c.role in WRITABLE); hands.fill(w.id, "open calculator", field); hands.keys(w.id, "enter"); time.sleep(5); shot("order"); quartz(6)
    return [p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"] == "Calculator"]

@step("What it says to it")
def _(): return told(hands.look(nexus().id))

@step("An order about a window: what is in this window")
def _():
    w = nexus(); field = next(c for c in hands.look(w.id) if c.role in WRITABLE); hands.fill(w.id, "press 7 in calculator", field); hands.keys(w.id, "enter"); time.sleep(6); shot("press"); return told(hands.look(w.id))

@step("What stands in the Calculator")
def _(): return [c.name for w in hands.windows() if w.app == "calculator" for c in hands.look(w.id) if c.role == "text"][:4]

@step("What the service itself says of its rights")
def _():
    import re
    log = Path.home() / "Library/Application Support/NEXUS"; print("   ", sorted(one.name for one in log.iterdir()))

@step("The side bar and the pages")
def _():
    w = nexus(); n = 0
    for page in ("Conversation", "Projects", "History", "Settings"):
        try: press(page, after=2.5); shot("page-" + page.lower())
        except Exception as error: print("    !!", page, error)
    return told([c for c in hands.look(w.id) if c.role != "menuitem"], 70)

@step("The settings, page by page")
def _():
    press("Open at login", frozenset({"checkbox", "switch", "button"}), after=2); shot("settings-login")
    for page in ("Advanced", "Phone", "Diagnostics", "Updates"):
        try: press(page, after=2.5); shot("settings-" + page.lower())
        except Exception as error: print("    !!", page, error)
    press("Center", after=2)

@step("The whole screen, and back")
def _():
    w = nexus(); hands.keys(w.id, "f11"); time.sleep(3); shot("whole-screen"); hands.keys(nexus().id, "f11"); time.sleep(3); shot("window-again")

@step("Its red button leaves it in the bar at the top")
def _():
    hands_close = next(b for b in ("AXCloseButton",)); from nexus.infrastructure.hands import macos as m
    w = nexus(); m.AXUIElementPerformAction(m._get(hands._element(w.id), hands_close), "AXPress"); time.sleep(3); shot("closed")
    return windows(), [p.info["name"] for p in psutil.process_iter(["name"]) if "nexus" in (p.info["name"] or "").lower()], [a.activationPolicy() for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications() if a.bundleIdentifier() == NAME]

@step("The menu of its sign")
def _():
    seen = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
    signs = [one for one in seen if one["kCGWindowOwnerName"] == "NEXUS" and one["kCGWindowLayer"] == 25]; print("   ", [(dict(o["kCGWindowBounds"])) for o in signs])
    if not signs:  # from macOS 26 on all signs are drawn by one program of the system
        signs = sorted((one for one in seen if one["kCGWindowOwnerName"] == "Control Center" and str(one.get("kCGWindowName")).startswith("Item-")), key=lambda one: one["kCGWindowBounds"]["X"])
    at = signs[0]["kCGWindowBounds"]; hands._click((int(at["X"] + at["Width"] / 2), int(at["Y"] + at["Height"] / 2))); time.sleep(1.2); shot("menu"); quartz(6)
    hands._tap(53); time.sleep(0.5)

def seen_after(what):
    """Seconds from the keys until the line can be seen, by pictures of the lower part of the screen."""
    import io, numpy as np
    from PIL import Image
    def look():
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as file:
            subprocess.run(["screencapture", "-x", "-R", "240,600,540,90", file.name]); return np.asarray(Image.open(file.name).convert("L"), dtype=float)
    before = look(); began = time.monotonic(); what(); times = []
    while time.monotonic() - began < 4:
        now = look(); times.append((round(time.monotonic() - began, 2), round(float(np.abs(now - before).mean()), 1)))
    return times

HELD = Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskShift

@step("The small window, by its keys")
def _():
    print("   ", seen_after(lambda: hands._tap(49, HELD))); shot("small"); quartz(6); hands._tap(53); time.sleep(2)
    print("   ", seen_after(lambda: hands._tap(49, HELD))); hands._tap(53); time.sleep(20)
    print("   ", seen_after(lambda: hands._tap(49, HELD))); shot("small-again")

@step("An order in the small window")
def _():
    hands._type("what time is it"); time.sleep(0.4); shot("small-written"); hands._tap(36); time.sleep(3); shot("small-answered"); quartz(6)

@step("The small window goes")
def _():
    hands._tap(53); time.sleep(1.5); shot("small-gone"); quartz(6)

@step("It starts with the computer")
def _():
    folder = Path.home() / "Library/LaunchAgents"; return [(f.name, f.read_text()[:900]) for f in folder.glob("*")] if folder.exists() else "no folder"

@step("What its log says")
def _():
    log = Path.home() / "Library/Application Support/NEXUS/logs/nexus.log"; print(log.read_text()[-3500:])
