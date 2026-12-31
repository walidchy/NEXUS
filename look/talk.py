"""Talks with the installed NEXUS on a Mac through a sound device that plays into its own microphone, and looks at the screen."""
import json, os, subprocess, sys, threading, time, urllib.request, wave
from datetime import datetime
from pathlib import Path

import numpy as np
import psutil
import Quartz
import sounddevice as sd

sys.path.insert(0, "backend")
from nexus.infrastructure.hands import macos as m

OUT = Path("out"); OUT.mkdir(exist_ok=True)
APP, NAME = "/Applications/NEXUS.app", "com.walidchyboub.nexus"
SERVICE = f"{APP}/Contents/Resources/service/nexus-service"
HOME = Path.home() / "Library/Application Support/NEXUS"
KEY, PORT, RATE = "c" * 40, 47860, 16_000
CABLE = next(i for i, d in enumerate(sd.query_devices()) if "BlackHole" in d["name"])
hands, began = m.MacHands(), time.monotonic()

def say(*what): print(f"{time.monotonic() - began:6.1f} s ", *what, flush=True)

def ask(method, path, body=None):
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/api{path}", method=method, headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}, data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(request, timeout=60) as answer:
        raw = answer.read(); return json.loads(raw) if raw[:1] in b"[{\"" else raw

def windows():
    shown = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    return [(o["kCGWindowOwnerName"], o.get("kCGWindowName") or "", o["kCGWindowLayer"], int(o["kCGWindowBounds"]["Width"]), int(o["kCGWindowBounds"]["Height"])) for o in Quartz.CGWindowListCopyWindowInfo(shown, 0) if o["kCGWindowBounds"]["Height"] > 60 and o["kCGWindowOwnerName"] not in {"Dock", "Window Server"}]
def nexus():
    mine = [w for w in windows() if w[0] == "NEXUS"]; return {("whole" if w[2] == 0 else "little"): w for w in mine}
def seen(): return "; ".join(f"{a}: {t[:40]} {w}x{h}{' over all' if l else ''}" for a, t, l, w, h in windows())[:400]
def picture(name): subprocess.run(["screencapture", "-x", str(OUT / f"{name}.png")])

class Recorder:
    def __init__(self): self.at = 0
    def new(self):
        file = next((p for p in (HOME / "logs/voice.jsonl", HOME / "voice.jsonl") if p.is_file()), None)
        if file is None: return []
        lines = file.read_text(encoding="utf-8").splitlines(); fresh, self.at = lines[self.at:], len(lines); return [json.loads(l) for l in fresh]

def until(what, look, patience=30):
    end = time.monotonic() + patience
    while time.monotonic() < end:
        if found := look(): return found
        time.sleep(0.1)
    say("WAITED IN VAIN for", what)

LINES, HANDS = np.load("look/lines.npz"), np.load("backend/tests/sounds/sudden.npz")
def play(sound):
    wide = np.interp(np.arange(0, len(sound), RATE / 48000), np.arange(len(sound)), sound).astype(np.float32)
    sd.play(np.concatenate([np.zeros(4800, np.float32), wide]), 48000, device=CABLE); sd.wait(); return time.time()
def speak(line): say(f"somebody says: {line}"); return play(LINES[line].astype(np.float32) / 32768)
def clap():
    say("somebody claps twice"); sound, hit = np.zeros(int(1.2 * RATE), np.float32), HANDS["laptop"].astype(np.float32) / 32768 * 0.6
    for n in range(2): at = int((0.2 + n * 0.32) * RATE); sound[at : at + len(hit)] += hit
    return play(np.clip(sound, -1, 1))

def told(book, seconds, ended):
    found, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        for line in book.new(): line["after"] = round(datetime.fromisoformat(line["at"]).timestamp() - ended, 2); found.append(line)
        time.sleep(0.1)
    for line in found:
        if line["kind"] not in {"rest"}: say("     ", f"{line['after']:+.2f} s", line["kind"], {k: v for k, v in line.items() if k not in {"at", "t", "run", "kind", "after"}})
    return found

def allowed():
    """The question of macOS, answered as a person does it: with a click on Allow."""
    asks = [o for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if o["kCGWindowOwnerName"] == "UserNotificationCenter" and o["kCGWindowBounds"]["Height"] > 150]
    if not asks: return False
    at = asks[0]["kCGWindowBounds"]; say("macOS asks:", dict(at)); picture("0-asked"); hands._click((int(at["X"] + at["Width"] * 0.72), int(at["Y"] + at["Height"] - 31))); time.sleep(2); return True

def alive():
    try: ask("GET", "/state"); return True
    except Exception: return False

def given():
    for service, base in (("kTCCServiceMicrophone", str(Path.home())), ("kTCCServiceAccessibility", ""), ("kTCCServiceScreenCapture", "")):
        words = f"INSERT OR REPLACE INTO access (service, client, client_type, auth_value, auth_reason, auth_version, flags) VALUES ('{service}', '{NAME}', 0, 2, 4, 1, 0)"
        done = subprocess.run(["sudo", "sqlite3", base + "/Library/Application Support/com.apple.TCC/TCC.db", words], capture_output=True, text=True); say(service, done.returncode, done.stderr.strip())

def prepare(**voice):
    service = subprocess.Popen([SERVICE, "serve", "--port", str(PORT)], env={**os.environ, "NEXUS_TOKEN": KEY}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until("the service", alive, 90)
        for pack in ("ears", "voice", "voice-george"): ask("POST", f"/downloads/{pack}")
        def ready():
            packs = {p["id"]: p for p in ask("GET", "/downloads")}; return all(packs[p]["state"] == "ready" for p in ("ears", "voice", "voice-george"))
        say("parts are here" if until("the parts", ready, 600) else "NOT ALL PARTS")
        later = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 20 * 3600))
        ask("PATCH", "/settings", {"interface": {"name": "Sam", "reply_in": "en"}, "trust": "full", "trust_chosen": True, "desktop_control": True, "vision": True, "keep_heard_until": later, "voice": {"microphone": True, "wake_word": True, "claps": True, "speak": True, **voice}})
        ask("PATCH", "/settings", {"voice": {"speaker": "george"}})
    finally: service.terminate(); service.wait(20)

def family():
    return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "") in {"NEXUS", "nexus-service"} or (p.info["name"] or "").startswith("com.apple.WebKit")]
def costs(what, seconds=20):
    def spent(): return {p.pid: (p.info["name"], sum(p.cpu_times()[:2])) for p in family()}
    before = spent(); time.sleep(seconds); after = spent()
    say(f"  the processor, {what}:", {f"{name} {pid}": round(100 * (s - before.get(pid, (0, 0))[1]) / seconds, 1) for pid, (name, s) in after.items()}, "percent of one of", os.cpu_count())

def main():
    say(sd.query_devices()); given(); prepare(shows="small"); recording = []
    subprocess.run(["open", APP], check=True); book = Recorder(); book.new()
    ear = sd.InputStream(samplerate=48000, channels=1, dtype="int16", device=CABLE, callback=lambda data, *_: recording.append(data[::3].copy())); ear.start()
    until("the window", lambda: nexus().get("whole"), 60)
    for at in (1, 3, 5): time.sleep(at if at == 1 else 2); picture(f"0-before-{at}")
    say("the microphone was allowed by a click:", until("a question", allowed, 12))
    for at in (1, 4, 8, 14): time.sleep({1: 1, 4: 3, 8: 4, 14: 6}[at]); picture(f"0-after-{at}")
    for line in book.new(): say("     ", line["kind"], {k: v for k, v in line.items() if k not in {"at", "t", "run", "kind"}})
    picture("0-started"); costs("the window open, and it waits for a call")
    window = next(w for w in hands.windows() if w.app == "nexus"); m.AXUIElementPerformAction(m._get(hands._element(window.id), "AXCloseButton"), "AXPress"); time.sleep(3)
    say("closed:", seen()); costs("only in the bar at the top, and it waits for a call")
    def step(name, act, first=4.0, then=8.0):
        ended = act(); told(book, first, ended); say("  on the screen:", seen()); picture(name); told(book, then, ended)
    step("1-claps", clap)
    step("2-time", lambda: speak("What time is it?"))
    step("3-notepad", lambda: speak("Open Notepad.")); say("  and then:", seen())
    step("4-memory", lambda: speak("What is consuming my RAM?"), then=12.0)
    step("5-sum", lambda: speak("What is seventeen percent of two hundred?"), 5.0, 3.0)
    step("6-louder", lambda: speak("A bit louder."), 4.0, 4.0)
    step("7-youtube", lambda: speak("Open YouTube."), 8.0, 8.0); say("  and then:", seen())
    step("7-search", lambda: speak("Type weather in Rabat in the search bar."), 8.0, 8.0); say("  and then:", seen())
    step("7-close", lambda: speak("Close YouTube."), 6.0, 6.0); say("  and then:", seen())
    step("8-weather", lambda: speak("What's the weather like?"), 6.0, 6.0)
    step("8-rabat", lambda: speak("Rabat."), 6.0, 6.0)
    ended = speak("Give me my briefing."); told(book, 12, ended); say("  on the screen:", seen()); picture("9-briefing")
    ended = speak("Stop."); told(book, 6.0, ended); picture("9-stopped")
    step("a-sleep", lambda: speak("Go to sleep."), 5.0, 3.0); say("  and then:", seen()); picture("a-asleep"); costs("asleep again")
    step("b-breath", lambda: speak("Hey Jarvis, open my downloads."), 8.0, 8.0); say("  and then:", seen())
    step("c-wake", lambda: speak("Wake up Jarvis."), 5.0, 5.0); step("c-sleep", lambda: speak("Go to sleep."), 5.0, 3.0)
    ear.stop(); ear.close()
    with wave.open(str(OUT / "talk.wav"), "wb") as file: file.setnchannels(1); file.setsampwidth(2); file.setframerate(RATE); file.writeframes(np.concatenate(recording).tobytes())

try: main()
finally:
    picture("z-end")
    for file in (*HOME.rglob("voice.jsonl"), *HOME.rglob("nexus.log")): (OUT / file.name).write_bytes(file.read_bytes())
