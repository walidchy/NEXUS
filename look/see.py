"""The installed NEXUS works by sight in a page that paints itself, below its own small window, and is told so by voice.

Its model is a pretend Claude on this machine with real eyes: it is sent the picture that Claude would be sent, looks for a
colour in it, and points at the middle of that.
"""
import base64
import io
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image, ImageGrab

import cpu
import talk
from talk import HOME, OUT, RATE, WINDOW, Recorder, ask, nexus, notes, picture, say, seen, speak, told, until, windows

COLOURS = {"green": (24, 140, 70), "blue": (32, 80, 208), "white": (240, 240, 240)}
PAGE = """<!doctype html><meta charset="utf-8"><title>Shop</title>
<style>html, body { margin: 0; height: 100%; overflow: hidden; background: #101018 }</style>
<canvas id="board" tabindex="0"></canvas>
<script>
  const board = document.getElementById('board'), pen = board.getContext('2d');
  const cards = [
    { name: 'Add to cart', colour: '#188c46', ink: '#ffffff', x: 0.18, y: 0.34 },
    { name: 'Buy now', colour: '#2050d0', ink: '#ffffff', x: 0.55, y: 0.34 },
    { name: 'Write here', colour: '#f0f0f0', ink: '#101018', x: 0.18, y: 0.66 },
  ];
  let typed = '', did = [];
  const size = () => [innerWidth * 0.27, innerHeight * 0.2];
  const paint = () => {
    board.width = innerWidth; board.height = innerHeight;
    const [wide, high] = size();
    pen.fillStyle = did.length % 2 ? '#1c2a1c' : '#101018'; pen.fillRect(0, 0, innerWidth, innerHeight);
    pen.font = '28px "Segoe UI"';
    for (const card of cards) {
      const [x, y] = [card.x * innerWidth, card.y * innerHeight];
      pen.fillStyle = card.colour; pen.fillRect(x, y, wide, high);
      pen.fillStyle = card.ink; pen.fillText(card.name === 'Write here' && typed ? typed : card.name, x + 40, y + high / 2 + 8);
    }
    pen.fillStyle = '#a0a0b0'; pen.fillText('The shop. ' + did.join(', '), 40, 60);
  };
  board.addEventListener('click', ({ offsetX: x, offsetY: y }) => {
    const [wide, high] = size();
    const card = cards.find((one) => x >= one.x * innerWidth && x < one.x * innerWidth + wide && y >= one.y * innerHeight && y < one.y * innerHeight + high);
    did.push(card ? card.name : 'nothing'); document.title = 'Shop: ' + did.join(', '); paint(); board.focus();
  });
  addEventListener('keydown', ({ key }) => { if (key.length === 1) { typed += key; document.title = 'Shop, typed: ' + typed; paint(); } });
  addEventListener('resize', paint); paint();
</script>"""


class Brain:
    """What this Claude answers, by what was asked last and by how many steps were done since."""

    PLANS = {
        "green card": ["see", "green", "It is in the cart."],
        "blue one": ["see", "blue", "I have bought it."],
        "hello there": ["see", "white", "type", "I have written it."],
        "on my screen": ["see", "The page of a shop, with a green card, a blue one and a field."],
        "first one": ["see", "green", "One more is in the cart."],
    }

    def __init__(self) -> None:
        self.log: list[str] = []
        self.answered = time.monotonic()
        self.number = 0

    def answer(self, body: dict) -> list[dict]:
        came = time.monotonic()
        turns = body["messages"]
        at, words = max((place, " ".join(part["text"] for part in turn["content"] if part["type"] == "text")) for place, turn in enumerate(turns) if turn["role"] == "user" and any(part["type"] == "text" for part in turn["content"]))
        found = [(words.casefold().rfind(key), key) for key in self.PLANS]
        where, key = max(found)
        results = [part for turn in turns[at + 1 :] if turn["role"] == "user" for part in turn["content"] if part["type"] == "tool_result"]
        shown = next((part for result in reversed(results) for part in (result["content"] if isinstance(result["content"], list) else []) if part["type"] == "image"), None)
        said = results[-1]["content"] if results else ""
        said = said if isinstance(said, str) else said[0]["text"]
        offered = [tool["name"] for tool in body.get("tools", [])]
        pictures = json.dumps(body).count('"type": "image"')
        self.number += 1
        say(f"  [claude] request {self.number}, {came - self.answered:.2f} s after the last answer, {len(json.dumps(body)) // 1024} KB, {pictures} pictures, {len(offered)} tools; asked {words[-60:]!r}; step before: {said[:230]!r}")
        if where < 0:
            return [self._words("I hear you.")]
        plan = self.PLANS[key]
        if any(result_ and ("NOT RUN" in str(result_["content"]) or "refused" in str(result_["content"])) for result_ in results[-1:]):
            return [self._words("That did not go.")]
        step = plan[min(len(results), len(plan) - 1)]
        if step == "see":
            return [self._use("window_see", {})]
        if step == "type":
            return [self._use("window_type", {"lines": ["hello there"]})]
        if step in COLOURS:
            if shown is None:
                return [self._words("I was shown no picture.")]
            data = base64.b64decode(shown["source"]["data"])
            (OUT / f"see-{self.number:02d}-{step}.webp").write_bytes(data)
            points = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
            rows, columns = np.nonzero(np.abs(points - COLOURS[step]).max(axis=2) < 34)
            if len(rows) < 500:
                return [self._words(f"I see nothing {step}.")]
            # Beside the middle, where no letter is painted.
            x, y = int(np.median(columns)), int(np.median(rows))
            say(f"  [claude] sees {step} at {x}, {y} of a picture of {points.shape[1]} by {points.shape[0]}, {len(data) // 1024} KB")
            return [self._use("window_mouse", {"x": x, "y": y, "what": f"the {step} card"})]
        return [self._words(step)]

    def _use(self, name: str, given: dict) -> dict:
        return {"type": "tool_use", "id": f"toolu_{self.number:03d}", "name": name, "input": given}

    @staticmethod
    def _words(text: str) -> dict:
        return {"type": "text", "text": text}


BRAIN = Brain()


class Claude(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: object) -> None:
        pass

    def _send(self, body: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._send(json.dumps({"data": [{"id": "claude-haiku-5-5", "type": "model"}]}).encode())

    def do_HEAD(self) -> None:
        self._send(b"")

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        time.sleep(0.7)  # the time that a small model takes to begin
        blocks = BRAIN.answer(body)
        events: list[dict] = [{"type": "message_start", "message": {"id": "msg", "role": "assistant", "content": []}}]
        for place, block in enumerate(blocks):
            if block["type"] == "text":
                events += [
                    {"type": "content_block_start", "index": place, "content_block": {"type": "text", "text": ""}},
                    {"type": "content_block_delta", "index": place, "delta": {"type": "text_delta", "text": block["text"]}},
                ]
            else:
                events += [
                    {"type": "content_block_start", "index": place, "content_block": {**block, "input": {}}},
                    {"type": "content_block_delta", "index": place, "delta": {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}},
                ]
            events.append({"type": "content_block_stop", "index": place})
        reason = "tool_use" if any(block["type"] == "tool_use" for block in blocks) else "end_turn"
        events += [{"type": "message_delta", "delta": {"stop_reason": reason}}, {"type": "message_stop"}]
        self._send("".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode(), "text/event-stream")
        BRAIN.answered = time.monotonic()


class Film(threading.Thread):
    """Pictures of the screen, as fast as they come, while it is asked for."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.on, self.name, self.count, self.last = False, "", 0, None

    def run(self) -> None:
        while True:
            if not self.on:
                time.sleep(0.05)
                continue
            shot = ImageGrab.grab().convert("RGB")
            small = np.asarray(shot.resize((256, 192))).astype(int)
            if self.last is not None and np.abs(small - self.last).max() < 40 or self.count > 150:
                continue
            self.last = small
            shot.resize((1120, round(shot.height * 1120 / shot.width))).save(OUT / f"film-{self.name}-{self.count:03d}-{int(time.time() * 1000) % 1_000_000:06d}.jpg", quality=70)
            self.count += 1

    def begin(self, name: str) -> None:
        self.name, self.count, self.on = name, 0, True

    def end(self) -> None:
        self.on = False


def shop() -> str:
    """What the page says was done in it."""
    return next((one["title"] for one in windows() if one["title"].startswith("Shop")), "(no shop)")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 47999), Claude)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    film = Film()
    film.start()
    talk.prepare(shows="small")
    service = subprocess.Popen([str(talk.SERVICE), "serve", "--port", str(talk.PORT)], env={**talk.os.environ, "NEXUS_TOKEN": talk.KEY}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        until("the service", talk._alive, 90)
        say("the brain:", ask("PUT", "/mind", {"provider": "claude", "key": "sk-ant-pretend-key-of-this-trial-0000000000000000", "name": "claude-haiku-5-5"}))
        ask("PATCH", "/settings", {"trust": "full", "trust_chosen": True, "desktop_control": True, "vision": True})
    finally:
        service.terminate()
        service.wait(20)
    page = OUT / "shop.html"
    page.write_text(PAGE, encoding="utf-8")
    subprocess.Popen(["cmd", "/c", "start", "msedge", "--new-window", "--no-first-run", "--start-maximized", page.resolve().as_uri()])
    until("the shop", lambda: shop() != "(no shop)", 40)
    time.sleep(3)
    window = subprocess.Popen([str(WINDOW)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    book = Recorder()
    book.at = len(book.file.read_text(encoding="utf-8").splitlines()) if book.file.is_file() else 0
    watch, marks = cpu.Watch(OUT).begin(), [(time.time(), "starts")]
    try:
        until("the window", lambda: nexus().get("whole"), 60)
        time.sleep(20)
        if whole := nexus().get("whole"):
            talk.user.PostMessageW(whole["handle"], 0x0010, 0, 0)
        until("the window to go", lambda: "whole" not in nexus(), 15)
        time.sleep(3)
        say("closed:", seen(), "|", shop())
        marks.append((time.time(), "by sight"))

        def step(name: str, line: str, seconds: float) -> None:
            film.begin(name)
            ended = speak(line)
            told(book, seconds, ended)
            film.end()
            say("  the page says:", shop(), "| on the screen:", seen())
            picture(f"see-{name}")

        ended = speak("Hey Jarvis.")
        told(book, 5.0, ended)
        step("green", "Press the green card.", 11.0)
        step("screen", "What do you see on my screen?", 9.0)
        # The user goes on working beside the small window: their own click, on what lies below its empty part.
        before = shop()
        talk.click(700, 540)
        time.sleep(1.5)
        say("a click by hand beside the small window:", before, "->", shop(), "| on the screen:", seen())
        step("type", "Type hello there.", 13.0)
        step("blue", "Now press the blue one.", 11.0)
        time.sleep(2)  # it says its question, and a yes in the middle of that is another matter
        step("yes", "Yes.", 9.0)
        step("again", "Go back to the first one.", 11.0)
        step("sleep", "Go to sleep.", 6.0)
    finally:
        watch.end()
        try:
            cpu.told(watch, book.file, say, "sight", marks)
        except Exception as error:
            say("the processor could not be told:", repr(error))
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(window.pid)], capture_output=True)
        subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"], capture_output=True)
        for name in ("voice.jsonl", "nexus.log"):
            for file in HOME.rglob(name):
                (OUT / f"see-{name}").write_bytes(file.read_bytes())


if __name__ == "__main__":
    main()
