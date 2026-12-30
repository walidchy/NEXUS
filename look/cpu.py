"""What takes the processor while NEXUS rests, hears, thinks and speaks: every program, twice a second."""
import json
import os
import subprocess
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import psutil

EVERY = 0.5


class Watch:
    def __init__(self, out: Path) -> None:
        self.out, self.rows, self.threads = out, [], []
        self._ends = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def begin(self) -> "Watch":
        self._thread.start()
        return self

    def end(self) -> None:
        self._ends.set()
        self._thread.join(10)

    @staticmethod
    def _name(process: psutil.Process) -> str:
        name = process.info["name"] or "?"
        if name.lower() == "msedgewebview2.exe":
            line = " ".join(process.info["cmdline"] or [])
            kind = next((part.split("=")[1] for part in line.split() if part.startswith("--type=")), "browser")
            whose = "NEXUS" if "nexus" in line.lower() else "another"
            return f"webview {kind} of {whose}"
        return name

    def _run(self) -> None:
        before: dict[tuple[int, float], float] = {}
        names: dict[tuple[int, float], str] = {}
        own = os.getpid()
        last = time.monotonic()
        while not self._ends.wait(EVERY):
            now, took = time.monotonic(), defaultdict(float)
            for process in psutil.process_iter(["name", "cmdline", "cpu_times", "create_time"]):
                info = process.info
                if info["cpu_times"] is None or process.pid in {0, own}:
                    continue
                key = (process.pid, info["create_time"])
                spent = info["cpu_times"].user + info["cpu_times"].system
                if key in before:
                    if key not in names:
                        names[key] = self._name(process)
                    if spent > before[key]:
                        took[names[key]] += spent - before[key]
                before[key] = spent
            gap, last = now - last, now
            self.rows.append({"at": datetime.now(UTC).timestamp(), "took": {name: round(100 * value / gap, 1) for name, value in took.items() if value / gap > 0.002}})
            for process in psutil.process_iter(["name"]):
                if (process.info["name"] or "").lower().startswith("nexus-service"):
                    try:
                        self.threads.append((datetime.now(UTC).timestamp(), process.pid, {one.id: one.user_time + one.system_time for one in process.threads()}))
                    except psutil.Error:
                        pass


def modes(book: Path, since: float) -> list[tuple[float, str]]:
    found = []
    for line in book.read_text(encoding="utf-8").splitlines():
        one = json.loads(line)
        at = datetime.fromisoformat(one["at"]).timestamp()
        if one["kind"] == "mode" and at >= since - 60:
            found.append((at, one["to"]))
    return found


def told(watch: Watch, book: Path, say, label: str, marks: list[tuple[float, str]]) -> None:
    """The mean of every program in each state, in percent of one core. `marks` name what the harness did itself."""
    if not watch.rows:
        return
    changes = sorted([*modes(book, watch.rows[0]["at"])])
    sums: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    count: dict[str, int] = defaultdict(int)
    for row in watch.rows:
        mode = next((to for at, to in reversed(changes) if at <= row["at"] - EVERY / 2), "before")
        mark = next((name for at, name in reversed(marks) if at <= row["at"]), "")
        state = f"{mark}: {mode}"
        count[state] += 1
        for name, value in row["took"].items():
            sums[state][name] += value
    say(f"---- processor, {label}, in percent of one core ({psutil.cpu_count()} here)")
    for state, programs in sums.items():
        n = count[state]
        if n * EVERY < 2:
            continue
        mean = sorted(((name, value / n) for name, value in programs.items()), key=lambda pair: -pair[1])
        nexus = sum(value for name, value in mean if "nexus" in name.lower())
        say(f"  {state:34s} {n * EVERY:5.0f} s  NEXUS {nexus:6.1f}  | " + ", ".join(f"{name} {value:.1f}" for name, value in mean[:9] if value > 0.3))
    # The threads of the service, by what they took from the first to the last look in each state.
    by: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for (at, pid, first), (_, other, then) in zip(watch.threads, watch.threads[1:]):
        if pid != other:
            continue
        mode = next((to for when, to in reversed(changes) if when <= at), "before")
        for thread, spent in then.items():
            by[mode][thread] += max(0.0, spent - first.get(thread, spent))
    (watch.out / f"threads-{label}.json").write_text(json.dumps({mode: sorted(((t, round(s, 2)) for t, s in found.items() if s > 0.05), key=lambda p: -p[1])[:14] for mode, found in by.items()}, indent=1), encoding="utf-8")
    (watch.out / f"cpu-{label}.json").write_text(json.dumps(watch.rows), encoding="utf-8")


def stacks(out: Path, name: str, seconds: int) -> threading.Thread:
    """Where Python spends its time in the service, for so long, thread by thread."""
    def look() -> None:
        for one in psutil.process_iter(["name", "pid"]):
            if (one.info["name"] or "").lower().startswith("nexus-service"):
                pid = str(one.info["pid"])
                dump = subprocess.run(["py-spy", "dump", "--pid", pid], capture_output=True, text=True)
                (out / f"names-{name}-{pid}.txt").write_text(dump.stdout + dump.stderr, encoding="utf-8")
                subprocess.run(["py-spy", "record", "--pid", pid, "--duration", str(seconds), "--rate", "40", "--threads", "--format", "raw", "--output", str(out / f"stacks-{name}-{pid}.txt")], capture_output=True, text=True)
    thread = threading.Thread(target=look, daemon=True)
    thread.start()
    return thread
