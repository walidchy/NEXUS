import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, "backend")
from nexus.infrastructure.hands.macos import MacHands
out = Path("out"); out.mkdir(exist_ok=True); hands = MacHands(); page = Path("look/page.html").resolve()
for app in ("Safari", "Google Chrome"):
    subprocess.run(["open", "-a", app, str(page)]); time.sleep(12)
    subprocess.run(["screencapture", "-x", str(out / f"{app.split()[-1].lower()}.png")])
    print(app, [w.title for w in hands.windows() if app.lower() in w.app])
    for w in hands.windows():
        if app.lower() in w.app: print("   ", [c.name for c in hands.look(w.id) if "webgl" in c.name.lower() or "RED" in c.name][:4])
