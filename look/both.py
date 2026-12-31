"""The same talk with the NEXUS that is installed, twice, and what it takes of the computer: `both.py old`, `both.py new`."""
import json
import os
import statistics
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).parent))
import cpu
import talk

# Nothing but the talk itself is to cost anything here.
os.environ["SHORT"] = "1"
cpu.stacks = lambda *_: None
talk.watch_threads = lambda *_: None


class Memory(threading.Thread):
    """What the programs of NEXUS hold for themselves, every four seconds, in MB."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.rows, self.ends = [], threading.Event()

    def run(self) -> None:
        while not self.ends.wait(4):
            held: dict[str, float] = defaultdict(float)
            for process in psutil.process_iter(["name", "cmdline"]):
                name = (process.info["name"] or "").lower()
                line = " ".join(process.info["cmdline"] or []).lower()
                if not (name.startswith("nexus") or (name == "msedgewebview2.exe" and "nexus" in line)):
                    continue
                try:
                    held["service" if "service" in name else "window"] += process.memory_full_info().uss / 1024**2
                except psutil.Error:
                    pass
            self.rows.append((time.time(), dict(held)))


def first_sounds(book: Path, since: float) -> list[float]:
    """Seconds from the last word of an order to the first sound of its answer."""
    lines = [json.loads(line) for line in book.read_text(encoding="utf-8").splitlines()]
    at = lambda line: datetime.fromisoformat(line["at"]).timestamp()  # noqa: E731
    found, waits = [], None
    for line in lines:
        if at(line) < since:
            continue
        if line["kind"] == "heard":
            waits = at(line) - line["waited_ms"] / 1000
        elif line["kind"] == "decision" and not (line["to_nexus"] and line["did"] == "order"):
            waits = None
        elif line["kind"] == "audio" and line.get("kind_of") == "speech" and waits:
            found.append(round(at(line) - waits, 2))
            waits = None
    return found


def main(which: str) -> None:
    for shows in ("full", "small"):
        talk.prepare(shows=shows)
        memory, since = Memory(), time.time()
        memory.start()
        named = f"{which}-{shows}"
        # The steps of the small talk, with whichever window comes at a call.
        told = cpu.told
        cpu.told = lambda watch, book, say, label, marks: (told(watch, book, say, named, marks), marks_of.update(marks=marks))
        marks_of: dict = {}
        try:
            talk.conversation(shows)
        finally:
            memory.ends.set()
            cpu.told = told
        marks = marks_of.get("marks", [])
        by: dict[str, list[dict]] = defaultdict(list)
        for at, held in memory.rows:
            by[next((name for when, name in reversed(marks) if when <= at), "before")].append(held)
        for name, rows in by.items():
            service = statistics.median(row.get("service", 0) for row in rows)
            window = statistics.median(row.get("window", 0) for row in rows)
            most = max(sum(row.values()) for row in rows)
            talk.say(f"memory, {named}, {name}: service {service:.0f} MB, window {window:.0f} MB, the most of both {most:.0f} MB")
        sounds = first_sounds(talk.Recorder().file, since)
        talk.say(f"first sound, {named}: {sounds}, median {statistics.median(sounds) if sounds else 'none'}")


main(sys.argv[1])
