"""How long each part of the briefing takes on this computer, and what it waits for."""
import asyncio
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from nexus.application import briefing as B
from nexus.bootstrap import build


def timed(owner, name, label=None):
    was = getattr(owner, name)
    def call(*a, **k):
        t = time.perf_counter()
        try:
            return was(*a, **k)
        finally:
            print(f"      {label or name}: {time.perf_counter() - t:.2f} s", flush=True)
    setattr(owner, name, call)


async def main() -> None:
    nexus = build(Path(tempfile.mkdtemp()))
    t = time.perf_counter(); nexus.refresh_applications(); print(f"applications {time.perf_counter() - t:.2f} s")
    await nexus.operator._box.day.choose_place("Rabat")
    t = time.perf_counter(); found = await nexus.operator.look_for_projects(); print(f"looked for projects {time.perf_counter() - t:.2f} s", found)
    for place in (Path.cwd().parent, Path.cwd()):
        t = time.perf_counter(); state = B.git_state(place); print(f"git_state {place} {time.perf_counter() - t:.2f} s", state)
    timed(nexus.monitor, "sample"); timed(B, "git_state"); timed(nexus.operator._box.projects, "all", "projects")
    print("projects:", [p.path for p in nexus.operator._box.projects.all()])
    weather = B.Briefing._weather
    async def slow(self):
        t = time.perf_counter()
        try:
            return await weather(self)
        finally:
            print(f"      weather: {time.perf_counter() - t:.2f} s", flush=True)
    B.Briefing._weather = slow
    here = asyncio.get_running_loop()
    main_thread = threading.main_thread().ident
    for text in ("Give me my briefing.", "Give me my briefing.", "What's the weather like?", "What time is it?", "Give me my briefing."):
        stop = threading.Event()
        def watch() -> None:
            began = time.perf_counter()
            while not stop.wait(0.4):
                print(f"   ... {time.perf_counter() - began:.1f} s")
                for ident, frame in sys._current_frames().items():
                    if ident == threading.get_ident(): continue
                    lines = [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in traceback.extract_stack(frame)][-6:]
                    print("        ", "main" if ident == main_thread else "side", " > ".join(lines))
        thread = threading.Thread(target=watch); thread.start()
        t = time.perf_counter()
        reply = await nexus.operator.submit(text)
        ready = time.perf_counter() - t
        await nexus.operator.wait()
        stop.set(); thread.join()
        print(f"{text!r}: reply {ready:.2f} s, over {time.perf_counter() - t:.2f} s: {reply.message['text']!r}", flush=True)
    await nexus.close()


asyncio.run(main())
