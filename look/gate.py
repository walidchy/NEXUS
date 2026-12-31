"""What a Mac says when NEXUS is opened for the first time after a download, and where it can be allowed."""
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "backend")
import Quartz
from nexus.infrastructure.hands.macos import MacHands
OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True); image = Path(sys.argv[1]).resolve()
hands = MacHands()
def run(*w): d = subprocess.run(w, capture_output=True, text=True); print("$", *[str(x)[:70] for x in w], "->", d.returncode, (d.stdout + d.stderr).strip()[:400], flush=True); return d
def shot(n): subprocess.run(["screencapture", "-x", str(OUT / f"{n}.png")])
def seen():
    for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)[:9]: print("    ", o["kCGWindowOwnerName"], repr(o.get("kCGWindowName")), o["kCGWindowLayer"], {k: int(v) for k, v in o["kCGWindowBounds"].items()})
MARK = "0083;%x;Safari;00000000-0000-0000-0000-000000000000" % int(time.time())
run("spctl", "--status"); run("pkill", "-f", "NEXUS.app"); time.sleep(2); run("rm", "-rf", "/Applications/NEXUS.app")
run("xattr", "-w", "com.apple.quarantine", MARK, str(image)); run("open", str(image)); time.sleep(6); shot("image"); seen()
volume = next((v for v in Path("/Volumes").iterdir() if v.name.startswith("NEXUS")), None); print(volume, [p.name for p in volume.iterdir()] if volume else None)
run("ditto", f"{volume}/NEXUS.app", "/Applications/NEXUS.app"); run("xattr", "-l", "/Applications/NEXUS.app"); run("spctl", "-a", "-vv", "/Applications/NEXUS.app")
if "quarantine" not in run("xattr", "/Applications/NEXUS.app").stdout: run("xattr", "-w", "com.apple.quarantine", MARK, "/Applications/NEXUS.app")
subprocess.Popen(["open", "/Applications/NEXUS.app"]); time.sleep(12); shot("asked"); seen()
for w in hands.windows():
    try: print("  ", w, [(c.role, c.name[:160]) for c in hands.look(w.id) if c.role in {"text", "button"}][:12])
    except Exception as e: print("  ", w, e)
asks = [o for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if o["kCGWindowOwnerName"] == "CoreServicesUIAgent" and o["kCGWindowBounds"]["Height"] > 150]
print("the question:", [dict(o["kCGWindowBounds"]) for o in asks])
at = asks[0]["kCGWindowBounds"]; hands._click((int(at["X"] + at["Width"] / 2), int(at["Y"] + at["Height"] - 29))); time.sleep(2); shot("after")
print("still in Applications:", Path("/Applications/NEXUS.app").exists())
run("open", "x-apple.systempreferences:com.apple.preference.security?Security"); time.sleep(7); shot("settings"); seen()
for w in hands.windows():
    if w.app == "system settings": print("  ", w, [(c.role, c.name[:120], c.beyond) for c in hands.look(w.id) if c.role in {"text", "button"} and ("NEXUS" in c.name or "Open" in c.name or "blocked" in c.name)])
