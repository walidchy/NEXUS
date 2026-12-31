"""What happens after the user has allowed NEXUS: does macOS also start the service inside of it? For a computer that is thrown away."""
import subprocess, sys, time
from pathlib import Path
sys.path[:0] = ["backend", "scripts/macos"]
import psutil, Quartz
import check_install as c
from nexus.infrastructure.hands.macos import MacHands
OUT = Path("out"); OUT.mkdir(parents=True, exist_ok=True)
hands = MacHands(); APP = "/Applications/NEXUS.app"; SERVICE = APP + "/Contents/Resources/service/nexus-service"
def run(*w, most=500): d = subprocess.run(w, capture_output=True, text=True); print("$", *[str(x)[:90] for x in w], "->", d.returncode, (d.stdout + d.stderr).strip()[:most], flush=True); return d
def shot(n): subprocess.run(["screencapture", "-x", str(OUT / f"{n}.png")])
def seen():
    found = []
    for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)[:14]:
        if o["kCGWindowOwnerName"] in {"Window Server", "Spotlight", "Control Center", "Dock"}: continue
        b = {k: int(v) for k, v in o["kCGWindowBounds"].items()}; found.append((o["kCGWindowOwnerName"], b)); print("     seen:", o["kCGWindowOwnerName"], repr(o.get("kCGWindowName")), b, flush=True)
    return found
def owner(name): return next((b for o, b in seen() if o == name), None)
def click(x, y):
    for kind in (Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, kind, (x, y), 0)); time.sleep(0.1)
def over():
    for one in [*c.named(c.WINDOW), *c.named(c.SERVICE)]:
        try: one.kill()
        except Exception as error: print(error)
    time.sleep(2)
def fresh():
    over(); run("rm", "-rf", APP); run("ditto", "/tmp/nexus-image/NEXUS.app", APP)
def mark(flag): return "%s;%x;Safari;11111111-2222-3333-4444-555555555555" % (flag, int(time.time()))
def state(): 
    for path in (APP, APP + "/Contents/MacOS/NEXUS", SERVICE): run("xattr", "-p", "com.apple.quarantine", path)
def answers(patience=40):
    ends = time.monotonic() + patience
    while time.monotonic() < ends:
        if port := c.port(): return port
        time.sleep(0.5)
    return 0
print("=== nothing is marked: how long the service takes"); fresh(); began = time.monotonic(); run("open", APP); print("    listens:", answers(), round(time.monotonic() - began, 1), "s"); shot("0-plain")
print("=== the program is not marked, all inside of it is"); fresh(); run("xattr", "-r", "-w", "com.apple.quarantine", mark("0083"), APP)
for path in (APP, APP + "/Contents", APP + "/Contents/MacOS", APP + "/Contents/MacOS/NEXUS", APP + "/Contents/Info.plist"): run("xattr", "-d", "com.apple.quarantine", path)
state(); began = time.monotonic(); run("open", APP); print("    listens:", answers(), round(time.monotonic() - began, 1), "s"); seen(); shot("1-inside-marked")
print("=== the program carries the mark of one that was allowed"); fresh(); run("xattr", "-r", "-w", "com.apple.quarantine", mark("0183"), APP); run("xattr", "-w", "com.apple.quarantine", mark("01c3"), APP)
state(); began = time.monotonic(); run("open", APP); print("    listens:", answers(), round(time.monotonic() - began, 1), "s"); seen(); shot("2-allowed-mark")
print("=== the way of a user")
run("bash", "-c", "plutil -p /System/Library/Security/authorization.plist | grep -i 'syspolicy\\|gatekeeper\\|\"com.apple.security\\|system.preferences.security' | head -40", most=3000)
rights = subprocess.run(["bash", "-c", "plutil -p /System/Library/Security/authorization.plist | grep -io '\"[a-z.-]*\\(syspolicy\\|gatekeeper\\)[a-z.-]*\"' | tr -d '\"' | sort -u"], capture_output=True, text=True).stdout.split()
for right in [*rights, "system.preferences.security", "system.preferences"]: run("sudo", "security", "authorizationdb", "write", right, "allow")
fresh(); run("xattr", "-r", "-w", "com.apple.quarantine", mark("0083"), APP); subprocess.Popen(["open", APP]); time.sleep(10); shot("3-asked")
if box := owner("CoreServicesUIAgent"): click(box["X"] + 70, box["Y"] + box["Height"] - 31)
time.sleep(2); run("open", "x-apple.systempreferences:com.apple.preference.security?Security"); time.sleep(8)
window = next((w for w in hands.windows() if w.app == "system settings"), None); print(window)
button = next((one for one in hands.look(window.id) if one.name.startswith("Open Anyway")), None) if window else None; print(button)
if button:
    hands.press(window.id, button); time.sleep(4); shot("4-question")
    if box := owner("CoreServicesUIAgent"): click(box["X"] + box["Width"] // 2, box["Y"] + box["Height"] - 65)
    time.sleep(5); shot("5-after-open-anyway"); seen()
    began = time.monotonic(); print("    listens:", answers(60), round(time.monotonic() - began, 1), "s"); shot("6-then"); seen(); state()
    print("    runs:", [(p.info["name"], p.pid) for p in psutil.process_iter(["name"]) if p.info["name"] in {"NEXUS", "nexus-service"}])
    over(); print("=== opened once more"); began = time.monotonic(); run("open", APP); print("    listens:", answers(), round(time.monotonic() - began, 1), "s"); seen(); shot("7-once-more")
run("bash", "-c", "log show --last 6m --style compact --predicate 'process == \"syspolicyd\" OR process == \"CoreServicesUIAgent\"' 2>/dev/null | grep -i nexus | tail -40 | cut -c1-260", most=9000)
over()
