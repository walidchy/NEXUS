"""Talks with the installed NEXUS through a sound card that plays into its own microphone, and looks at the screen."""
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
import wave
from ctypes import wintypes
from pathlib import Path

import numpy as np
import sounddevice as sd
from PIL import ImageGrab

OUT = Path("out"); OUT.mkdir(exist_ok=True)
PROGRAM = Path(os.environ["LOCALAPPDATA"]) / "NEXUS"
SERVICE, WINDOW = PROGRAM / "service" / "nexus-service.exe", PROGRAM / "NEXUS.exe"
HOME = Path(os.environ["RUNNER_TEMP"]) / "nexus-home"
KEY, PORT, RATE = "c" * 40, 47860, 16_000
os.environ["NEXUS_HOME"] = str(HOME)
began = time.monotonic()


def say(*what: object) -> None:
    print(f"{time.monotonic() - began:6.1f} s ", *what, flush=True)


def ask(method: str, path: str, body: object = None) -> object:
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/api{path}", method=method, headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}, data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(request, timeout=60) as answer:
        raw = answer.read()
        return json.loads(raw) if raw[:1] in b"[{\"" else raw


# -- the windows -------------------------------------------------------------------------------------------------
user = ctypes.windll.user32
user.SetProcessDPIAware()

def windows() -> list[dict]:
    """The windows a person sees, from front to back."""
    found: list[dict] = []
    front = user.GetForegroundWindow()
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(handle: int, _: int) -> bool:
        if user.IsWindowVisible(handle) and user.GetWindowTextLengthW(handle):
            title = ctypes.create_unicode_buffer(200); user.GetWindowTextW(handle, title, 200)
            box = wintypes.RECT(); user.GetWindowRect(handle, ctypes.byref(box))
            process = wintypes.DWORD(); user.GetWindowThreadProcessId(handle, ctypes.byref(process))
            size = (box.right - box.left, box.bottom - box.top)
            if size[0] > 50 and size[1] > 50:
                found.append({"handle": handle, "title": title.value, "size": size, "front": handle == front, "small": bool(user.IsIconic(handle)), "process": process.value})
        return True
    user.EnumWindows(each, 0)
    return found

def nexus() -> dict[str, dict]:
    """The whole window and the small one, if they are on the screen."""
    mine = [w for w in windows() if w["title"] == "NEXUS" and not w["small"]]
    return {("whole" if w["size"][0] > 850 else "little"): w for w in mine}

def seen() -> str:
    return "; ".join(f"{w['title'][:40]} {w['size'][0]}x{w['size'][1]}{' (in front)' if w['front'] else ''}" for w in windows() if w["title"] not in {"Program Manager"})[:400]

def picture(name: str) -> None:
    ImageGrab.grab().save(OUT / f"{name}.png")


# -- the flight recorder -----------------------------------------------------------------------------------------
class Recorder:
    def __init__(self) -> None:
        self.file, self.at = HOME / "logs" / "voice.jsonl", 0
        for place in (HOME / "logs" / "voice.jsonl", HOME / "voice.jsonl"):
            if place.is_file(): self.file = place
    def new(self) -> list[dict]:
        if not self.file.is_file(): return []
        lines = self.file.read_text(encoding="utf-8").splitlines()
        fresh, self.at = lines[self.at:], len(lines)
        return [json.loads(line) for line in fresh]

def until(what: str, look, patience: float = 30):
    end = time.monotonic() + patience
    while time.monotonic() < end:
        if found := look(): return found
        time.sleep(0.1)
    say("WAITED IN VAIN for", what); return None

LINES = np.load("look/lines.npz")
HANDS = np.load("backend/tests/sounds/sudden.npz")

def play(sound: np.ndarray) -> float:
    """Into the cable, and the moment at which the last sound is out."""
    sd.play(np.concatenate([np.zeros(RATE // 10, np.float32), sound]), RATE); sd.wait()
    return time.time()

def speak(line: str) -> float:
    say(f"somebody says: {line}")
    return play(LINES[line].astype(np.float32) / 32768)

def clap() -> float:
    say("somebody claps twice")
    sound, hands = np.zeros(int(1.2 * RATE), np.float32), HANDS["laptop"].astype(np.float32) / 32768 * 0.6
    for n in range(2):
        at = int((0.2 + n * 0.32) * RATE); sound[at : at + len(hands)] += hands
    return play(np.clip(sound, -1, 1))

def told(book: Recorder, seconds: float, ended: float) -> list[dict]:
    """What the recorder writes in the next seconds, each with the time since the last sound of the person."""
    from datetime import datetime
    found, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        for line in book.new():
            line["after"] = round(datetime.fromisoformat(line["at"]).timestamp() - ended, 2); found.append(line)
        time.sleep(0.1)
    for line in found:
        if line["kind"] in {"rest"}: continue
        say("     ", f"{line['after']:+.2f} s", line["kind"], {k: v for k, v in line.items() if k not in {"at", "t", "run", "kind", "after"}})
    return found


# -- before: the parts and the settings --------------------------------------------------------------------------
def prepare(**voice: object) -> None:
    service = subprocess.Popen([str(SERVICE), "serve", "--port", str(PORT)], env={**os.environ, "NEXUS_TOKEN": KEY}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until("the service", lambda: _alive(), 90)
        for pack in ("ears", "voice", "voice-george"):
            ask("POST", f"/downloads/{pack}")
        def ready() -> bool:
            packs = {p["id"]: p for p in ask("GET", "/downloads")}
            return all(packs[p]["state"] == "ready" for p in ("ears", "voice", "voice-george"))
        say("parts are here" if until("the parts", ready, 600) else "NOT ALL PARTS")
        later = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 20 * 3600))
        ask("PATCH", "/settings", {"interface": {"name": "Sam", "reply_in": "en"}, "trust": "full", "trust_chosen": True, "keep_heard_until": later, "voice": {"microphone": True, "wake_word": True, "claps": True, "speak": True, **voice}})
        # How long George takes on this machine for ordinary answers.
        SHORT = [f"It is ten past {hour}." for hour in ("four", "five", "six")]
        CLAUSE = [f"Your {thing} is open in VS Code," for thing in ("project", "website", "homework")]
        LONG = [f"I found {many} PDF files in your downloads from this week." for many in ("three", "five", "nine")]
        for texts in (SHORT, CLAUSE, LONG):
            for speaker in ("atlas", "george"):
                ask("PATCH", "/settings", {"voice": {"speaker": speaker}})
                ask("POST", "/voice/speak", {"text": "Ready.", "language": "en"})
                times = []
                for text in texts:
                    start = time.monotonic(); sound = ask("POST", "/voice/speak", {"text": text, "language": "en"}); times.append(time.monotonic() - start)
                (OUT / f"{speaker}.wav").write_bytes(sound)
                with wave.open(str(OUT / f"{speaker}.wav")) as file: long = file.getnframes() / file.getframerate()
                say(f"{speaker:7} says {long:.1f} s in", " ".join(f"{t:.2f}" for t in times), "s:", texts[-1])
        ask("PATCH", "/settings", {"voice": {"speaker": "george"}})
    finally:
        service.terminate(); service.wait(20)

def _alive() -> bool:
    try: ask("GET", "/state"); return True
    except Exception: return False


def conversation(shows: str) -> None:
    say(f"==== the window that comes: {shows}")
    window = subprocess.Popen([str(WINDOW)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    book = Recorder(); book.at = len(book.file.read_text(encoding="utf-8").splitlines()) if book.file.is_file() else 0
    recording: list[np.ndarray] = []
    try:
        until("the window", lambda: nexus().get("whole"), 60)
        time.sleep(12)
        for line in book.new(): say("     ", line["kind"], {k: v for k, v in line.items() if k not in {"at", "t", "run", "kind"}})
        whole = nexus().get("whole")
        say("on the screen:", seen()); picture(f"{shows}-0-started")
        if whole: user.PostMessageW(whole["handle"], 0x0010, 0, 0)  # WM_CLOSE: it goes on near the clock
        until("the window to go", lambda: "whole" not in nexus(), 15)
        say("closed:", seen())
        ear = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", callback=lambda data, *_: recording.append(data.copy())); ear.start()
        for name, act in (("1-claps", clap), ("2-time", lambda: speak("What time is it?")), ("3-notepad", lambda: speak("Open Notepad.")), ("4-memory", lambda: speak("What is consuming my RAM?")), ("5-sleep", lambda: speak("Go to sleep.")), ("6-jarvis", lambda: speak("Hey Jarvis.")), ("7-sleep", lambda: speak("Go to sleep."))):
            ended = act()
            told(book, 3.0 if "sleep" in name else 4.0, ended)
            say("  on the screen:", seen()); picture(f"{shows}-{name}")
            told(book, 3.0 if "sleep" in name else 9.0, ended)
            if "notepad" in name:
                say("  and then:", seen()); picture(f"{shows}-{name}-later")
        ear.stop(); ear.close()
    finally:
        if recording:
            with wave.open(str(OUT / f"{shows}.wav"), "wb") as file:
                file.setnchannels(1); file.setsampwidth(2); file.setframerate(RATE); file.writeframes(np.concatenate(recording).tobytes())
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(window.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
        time.sleep(3)

try:
    prepare(shows="full")
    conversation("full")
    prepare(shows="small")
    conversation("small")
finally:
    for name in ("voice.jsonl", "nexus.log"):
        for file in HOME.rglob(name): (OUT / name).write_bytes(file.read_bytes())
