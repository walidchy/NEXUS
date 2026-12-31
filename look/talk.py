"""Talks with the installed NEXUS through a sound card that plays into its own microphone, and looks at the screen."""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from ctypes import wintypes
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).parent))
import cpu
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
# So many points of this screen are one point of a page.
SCALE = user.GetDpiForSystem() / 96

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
    return {("whole" if w["size"][0] > 850 * SCALE else "little"): w for w in mine}

def seen() -> str:
    return "; ".join(f"{w['title'][:40]} {w['size'][0]}x{w['size'][1]}{' (in front)' if w['front'] else ''}" for w in windows() if w["title"] not in {"Program Manager"})[:400]

def picture(name: str) -> None:
    ImageGrab.grab().save(OUT / f"{name}.png")


# -- the keyboard ------------------------------------------------------------------------------------------------
class Key(ctypes.Structure):
    _fields_ = [("code", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("more", ctypes.c_size_t)]
class Mouse(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("more", ctypes.c_size_t)]
class Either(ctypes.Union):
    _fields_ = [("key", Key), ("mouse", Mouse)]
class Input(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("one", Either)]

def send(one: Input) -> None:
    user.SendInput(1, ctypes.byref(one), ctypes.sizeof(Input)); time.sleep(0.02)

def type_in(text: str) -> None:
    for sign in text:
        for flags in (4, 4 | 2):  # as a letter, down and up
            one = Input(1); one.one.key = Key(0, ord(sign), flags, 0, 0); send(one)

def enter() -> None:
    for flags in (0, 2):
        one = Input(1); one.one.key = Key(13, 0, flags, 0, 0); send(one)

def click(x: int, y: int) -> None:
    user.SetCursorPos(x, y); time.sleep(0.15)
    for flags in (2, 4):
        one = Input(0); one.one.mouse = Mouse(0, 0, 0, flags, 0, 0); send(one)
    time.sleep(0.5)

def notepad() -> int:
    return user.FindWindowW("Notepad", None)

def notes() -> str:
    """What stands in Notepad."""
    for kind in ("RichEditD2DPT", "Edit"):
        if field := user.FindWindowExW(notepad(), None, kind, None):
            text = ctypes.create_unicode_buffer(4000); user.SendMessageW(field, 0x000D, 4000, text)
            return text.value
    return "(no Notepad)"

def front() -> str:
    title = ctypes.create_unicode_buffer(200); handle = user.GetForegroundWindow()
    user.GetWindowTextW(handle, title, 200); box = wintypes.RECT(); user.GetWindowRect(handle, ctypes.byref(box))
    return f"{title.value or '(nobody)'} {box.right - box.left}x{box.bottom - box.top}"

def writes_on(word: str) -> None:
    """Somebody was writing in Notepad and goes on writing."""
    was = notes(); type_in(word + " "); time.sleep(0.4)
    say(f"  typed “{word}”:", "Notepad has it" if notes() == was + word + " " else f"NOTEPAD DID NOT GET IT ({notes()!r})", "| in front:", front())

def somebody_works_in_notepad() -> None:
    subprocess.Popen(["notepad.exe"])
    until("Notepad", notepad, 20); time.sleep(1.5)
    user.SetWindowPos(notepad(), None, 20, 20, 900, 640, 0x0004)
    click(300, 60); click(300, 260)
    writes_on("one")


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
        ask("PATCH", "/settings", {"voice": {"speaker": "george"}})
    finally:
        service.terminate(); service.wait(20)

def _alive() -> bool:
    try: ask("GET", "/state"); return True
    except Exception: return False


def watch_threads(after: float) -> None:
    """What every thread of the service does, some seconds from now."""
    def look() -> None:
        time.sleep(after)
        import psutil
        for one in psutil.process_iter(["name", "pid"]):
            if (one.info["name"] or "").lower().startswith("nexus-service"):
                done = subprocess.run(["py-spy", "dump", "--pid", str(one.info["pid"])], capture_output=True, text=True)
                (OUT / f"threads-{one.info['pid']}-{int(time.time())}.txt").write_text(done.stdout + done.stderr, encoding="utf-8")
    threading.Thread(target=look, daemon=True).start()


def conversation(shows: str) -> None:
    say(f"==== the window that comes: {shows}")
    window = subprocess.Popen([str(WINDOW)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    book = Recorder(); book.at = len(book.file.read_text(encoding="utf-8").splitlines()) if book.file.is_file() else 0
    recording: list[np.ndarray] = []
    watch, marks = cpu.Watch(OUT).begin(), [(time.time(), "starts")]
    # In the second talk the user works in other programs, which take two of the four cores.
    works = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(2 if shows == "small" else 0)]
    mark = lambda name: marks.append((time.time(), name))

    def step(name: str, act, first: float = 4.0, then: float = 8.0) -> None:
        ended = act()
        told(book, first, ended); say("  on the screen:", seen()); picture(f"{shows}-{name}")
        told(book, then, ended)

    try:
        until("the window", lambda: nexus().get("whole"), 60)
        time.sleep(25); mark("window open"); time.sleep(30)
        for line in book.new(): say("     ", line["kind"], {k: v for k, v in line.items() if k not in {"at", "t", "run", "kind"}})
        whole = nexus().get("whole")
        say("on the screen:", seen()); picture(f"{shows}-0-started")
        if whole: user.PostMessageW(whole["handle"], 0x0010, 0, 0)  # WM_CLOSE: it goes on near the clock
        until("the window to go", lambda: "whole" not in nexus(), 15)
        time.sleep(3); mark("window closed"); cpu.stacks(OUT, f"{shows}-rest", 20); time.sleep(30)
        somebody_works_in_notepad()
        say("closed:", seen())
        ear = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", callback=lambda data, *_: recording.append(data.copy())); ear.start()
        mark("talk")
        cpu.stacks(OUT, f"{shows}-talk", 90)
        step("1-claps", clap)
        if shows == "small": writes_on("two")
        step("2-time", lambda: speak("What time is it?"))
        if shows == "small": writes_on("three")
        step("3-notepad", lambda: speak("Open Notepad."))
        say("  and then:", seen()); picture(f"{shows}-3-notepad-later")
        if "one" in notes(): writes_on("four")
        step("4-memory", lambda: speak("What is consuming my RAM?"), then=12.0)
        # Into the line to write on of the small window, which came by voice.
        if little := nexus().get("little"):
            box = wintypes.RECT(); user.GetWindowRect(little["handle"], ctypes.byref(box))
            say("somebody clicks into the line of the small window"); click((box.left + box.right) // 2, box.bottom - round(34 * SCALE))
            say("  in front:", front()); type_in("what is 12 times 12"); time.sleep(0.4); picture(f"{shows}-5-written"); enter()
            told(book, 6.0, time.time()); say("  on the screen:", seen()); picture(f"{shows}-5-answered")
        else:
            say("no small window to write in")
        if True:
            # What is asked of a browser: a page, words for its search bar, and the page away again.
            step("9-youtube", lambda: speak("Open YouTube."), 6.0, 8.0); say("  and then:", seen())
            step("9-search", lambda: speak("Type weather in Rabat in the search bar."), 6.0, 8.0); say("  and then:", seen())
            step("9-close", lambda: speak("Close YouTube."), 6.0, 6.0); say("  and then:", seen())
            step("9-music", lambda: speak("Play some music."), 8.0, 8.0); say("  and then:", seen())
            step("9-next", lambda: speak("Play the next one."), 5.0, 6.0); say("  and then:", seen())
            step("9-louder", lambda: speak("A bit louder."), 4.0, 4.0)
            step("9-song", lambda: speak("Open YouTube and play a song by The Neighbourhood."), 8.0, 8.0); say("  and then:", seen())
            step("9-remind", lambda: speak("Remind me in one minute to drink water."), 6.0, 4.0)
            step("9-pause", lambda: speak("Pause the music."), 4.0, 4.0)
            step("9-close-it", lambda: speak("Close it."), 6.0, 5.0); say("  and then:", seen())
            step("9-sum", lambda: speak("What is seventeen percent of two hundred?"), 5.0, 3.0)
        step("7-weather", lambda: speak("What's the weather like?"), 6.0, 6.0)
        if shows == "full":  # it asks for the city once, and keeps it
            step("7-rabat", lambda: speak("Rabat."), 6.0, 6.0)
        step("7-tomorrow", lambda: speak("And tomorrow?"), 6.0, 6.0)
        # Over its voice: it says the briefing, and somebody says “Stop” in the middle of it.
        ended = speak("Give me my briefing.")
        watch_threads(2.5)
        told(book, 12, ended); say("  on the screen:", seen()); picture(f"{shows}-8-briefing")
        ended = speak("Stop."); told(book, 6.0, ended); picture(f"{shows}-8-stopped")
        step("6-sleep", lambda: speak("Go to sleep."), 5.0, 3.0)
        say("  and then:", seen()); picture(f"{shows}-6-asleep")
        # Called again, with the order in the same breath.
        time.sleep(4)
        step("a-breath", lambda: speak("Hey Jarvis, open my downloads."), 7.0, 6.0); say("  and then:", seen())
        ear.stop(); ear.close()
    finally:
        watch.end()
        try:
            cpu.told(watch, book.file, say, shows, marks)
        except Exception as error:
            say("the processor could not be told:", repr(error))
        if recording:
            with wave.open(str(OUT / f"{shows}.wav"), "wb") as file:
                file.setnchannels(1); file.setsampwidth(2); file.setframerate(RATE); file.writeframes(np.concatenate(recording).tobytes())
        for one in works: one.kill()
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(window.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
        time.sleep(3)

if __name__ == "__main__":
    try:
        prepare(shows="full")
        conversation("full")
        prepare(shows="small")
        conversation("small")
    finally:
        for name in ("voice.jsonl", "nexus.log", "stumbles.txt"):
            for file in HOME.rglob(name): (OUT / name).write_bytes(file.read_bytes())
        import lzma
        for file in HOME.rglob("echo.bin"): (OUT / "echo.bin.xz").write_bytes(lzma.compress(file.read_bytes(), preset=1))
