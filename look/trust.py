"""Gives a small program the right to work in others while it runs, and prints what it sees of that. For a Mac that is thrown away."""
import os, plistlib, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(sys.argv[1]).resolve(); OUT.mkdir(parents=True, exist_ok=True)
APP, NAME = Path("/Applications/Probe.app"), "com.walidchyboub.probe"
LOGS = Path("/tmp/probe"); shutil.rmtree(LOGS, ignore_errors=True); LOGS.mkdir()
SYSTEM = "/Library/Application Support/com.apple.TCC/TCC.db"

def run(*words, check=False):
    done = subprocess.run(words, capture_output=True, text=True, timeout=120)
    if check and done.returncode: raise SystemExit(f"{words}: {done.stderr}")
    return (done.stdout + done.stderr).strip()

def sql(words, base=SYSTEM): return run("sudo", "sqlite3", base, words)
def step(name): print(f"\n=== {name}", flush=True)
shots = 0
def shot(name):
    global shots; shots += 1
    run("screencapture", "-x", str(OUT / f"{shots:02}-{name}.png"))
def logs(least=0):
    """What was written since the last time."""
    for who in ("app", "service"):
        file = LOGS / f"{who}.log"
        lines = file.read_text().splitlines() if file.exists() else []
        for line in lines[seen.get(who, 0):]: print("    ", line)
        seen[who] = len(lines)
seen = {}
def wait(seconds): time.sleep(seconds); logs()
def order(what): (LOGS / what).write_text("")

def build():
    shutil.rmtree(APP, ignore_errors=True)
    for part in ("Contents/MacOS", "Contents/Resources"): (APP / part).mkdir(parents=True)
    run("swiftc", "-O", str(HERE / "Probe.swift"), "-o", str(APP / "Contents/MacOS/Probe"), check=True)
    shutil.copy(APP / "Contents/MacOS/Probe", APP / "Contents/Resources/probe-service")
    (APP / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": NAME, "CFBundleExecutable": "Probe", "CFBundleName": "Probe", "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "1.0", "LSMinimumSystemVersion": "14.0", "LSUIElement": True}))
    run("codesign", "--force", "--sign", "-", str(APP / "Contents/Resources/probe-service"), check=True)
    run("codesign", "--force", "--sign", "-", str(APP), check=True)

def start(): run("open", str(APP)); time.sleep(3)
def stop(): run("pkill", "-f", "Probe.app"); time.sleep(1.5); seen.clear(); [one.unlink() for one in LOGS.glob("*")]

step("The system"); print(run("sw_vers")); print(sql(".schema access"))
print(sql("SELECT service, client, client_type, auth_value, auth_reason, auth_version, flags, indirect_object_identifier FROM access WHERE service LIKE '%Access%' OR service LIKE '%Event%' OR service LIKE '%Screen%'"))
print(sql(".tables"))
step("It is built, and started without any right"); build(); run("open", "-a", "TextEdit", "/etc/hosts"); time.sleep(4); start(); wait(3)

step("It asks for the right"); order("ask"); wait(4); shot("asked"); print(sql(f"SELECT service, client, auth_value, auth_reason FROM access WHERE client = '{NAME}'"))
step("It asks for all applications"); order("ask-all"); wait(4); shot("asked-all"); print(sql(f"SELECT service, client, auth_value, auth_reason FROM access WHERE client = '{NAME}'"))

step("The right is written down, and nothing else"); print(sql(f"INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, flags) VALUES ('kTCCServiceAccessibility', '{NAME}', 0, 2, 4, 1, 0)")); wait(5)
step("The keeper of the rights begins anew"); run("sudo", "killall", "tccd"); wait(5)
step("The first notice is given"); 
import AppKit
AppKit.NSDistributedNotificationCenter.defaultCenter().postNotificationName_object_userInfo_deliverImmediately_("com.apple.accessibility.api", None, None, True); wait(5)
step("The second notice is given"); print(run("notifyutil", "-p", "com.apple.tcc.access.changed")); wait(5)
step("The service runs a loop for a moment"); order("loop"); wait(4)
step("The service types into TextEdit"); run("open", "-e"); 
note = LOGS / "note.txt"; note.write_text("so: "); run("open", "-a", "TextEdit", str(note)); time.sleep(4); order("type"); wait(4); shot("typed")
step("It is started anew"); stop(); start(); wait(4); shot("anew")
step("The page of the settings"); run("open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"); time.sleep(9); shot("settings")
sys.path.insert(0, "backend")
from nexus.infrastructure.hands.macos import MacHands
hands = MacHands()
for w in hands.windows():
    if w.app == "system settings":
        for c in hands.look(w.id)[:90]: print("     ", c.role, repr(c.name[:90]), f"{c.left},{c.top} {c.width}x{c.height}", c.value[:40] if c.value else "", c.state)
for w in hands.windows():
    if w.app == "textedit": print("    ", w, [c.value[:60] for c in hands.look(w.id) if c.value][:3])
