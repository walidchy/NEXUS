"""The first opening after a download: Done, then System Settings, Privacy & Security, Open Anyway, and what comes then."""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "backend")
import Quartz
from nexus.infrastructure.hands.macos import MacHands
OUT = Path("out"); OUT.mkdir(parents=True, exist_ok=True)
hands = MacHands(); APP = "/Applications/NEXUS.app"
def run(*w): d = subprocess.run(w, capture_output=True, text=True); print("$", *[str(x)[:70] for x in w], "->", d.returncode, (d.stdout + d.stderr).strip()[:400], flush=True); return d
def shot(n): subprocess.run(["screencapture", "-x", str(OUT / f"{n}.png")])
def seen():
    found = []
    for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)[:12]:
        if o["kCGWindowOwnerName"] in {"Window Server", "Spotlight", "Control Center", "Dock"}: continue
        b = {k: int(v) for k, v in o["kCGWindowBounds"].items()}; found.append((o["kCGWindowOwnerName"], b)); print("    ", o["kCGWindowOwnerName"], repr(o.get("kCGWindowName")), o["kCGWindowLayer"], b, flush=True)
    return found
def click(x, y):
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), 0)); time.sleep(0.1)
def owner(name): return next((b for o, b in seen() if o == name), None)
run("xattr", "-w", "com.apple.quarantine", "0083;%x;Safari;00000000-0000-0000-0000-000000000000" % int(time.time()), APP)
subprocess.Popen(["open", APP]); time.sleep(10); shot("1-asked")
box = owner("CoreServicesUIAgent")
if box: click(box["X"] + 70, box["Y"] + box["Height"] - 31)
time.sleep(2); shot("2-done"); seen(); print("still there:", Path(APP).exists())
run("open", "x-apple.systempreferences:com.apple.preference.security?Security"); time.sleep(8); shot("3-settings")
window = next((w for w in hands.windows() if w.app == "system settings"), None); print(window)
if window:
    controls = hands.look(window.id)
    for c in controls: print("   ", c.role, repr(c.name[:140]), c.box if hasattr(c, "box") else "", c.beyond)
    button = next((c for c in controls if c.name.startswith("Open Anyway")), None)
    if button:
        try: hands.press(window.id, button.key)
        except Exception as e: print("press:", type(e).__name__, e)
        time.sleep(4); shot("4-anyway"); seen()
        for w in hands.windows()[:3]:
            try: print("   ", w, [(c.role, c.name[:120]) for c in hands.look(w.id)][:14])
            except Exception as e: print("   ", w, e)
        box = owner("CoreServicesUIAgent")
        if box:
            for y in (31, 65, 99): print("candidate row", box["Y"] + box["Height"] - y)
