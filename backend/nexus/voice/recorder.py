"""The flight recorder of the voice: one line for everything it heard, decided and did.

It answers what nobody can see from outside: why NEXUS woke, whether it took a sentence for itself, and how long
each stage took. The lines are in `logs/voice.jsonl` and never leave the computer. No sound is written, and no
words: only that something was heard, and how long it was. For a trial the user can ask for more, for one day at
a time: then the words are kept too, and three seconds of sound around every call.
"""

import contextlib
import json
import logging
import os
import time
import wave
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import psutil

from nexus.infrastructure.sound import BLOCK, RATE, Pcm

log = logging.getLogger(__name__)

KEPT = timedelta(days=7)
# A trial is asked for one day at a time, so that a forgotten switch does not go on writing down a room.
TRIAL = timedelta(hours=24)
_CLIP_BEFORE, _CLIP_AFTER = 2.0, 1.0  # seconds of sound kept around a call, in a trial
_REST_EVERY = 60.0  # seconds between two readings of what NEXUS costs while it rests


def heard_is_kept(until: str, now: datetime | None = None) -> bool:
    """Whether the user asked, less than a day ago, that what is heard be written down."""
    try:
        end = datetime.fromisoformat(until)
    except ValueError:
        return False
    now = now or datetime.now(UTC)
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return now < end <= now + TRIAL + timedelta(minutes=5)


class Recorder:
    def __init__(
        self,
        folder: Path | None,
        trial: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.monotonic,
        busy: Callable[[], float | None] = lambda: None,
    ) -> None:
        """`folder` is where the lines go: None writes nothing, for a NEXUS that is being tested. `busy` tells how much of
        the processor is at work, which is half of the answer when a turn took long."""
        self._folder, self._trial, self._clock, self.busy = folder, trial, clock, busy
        self._run = f"{os.getpid()}-{int(time.time())}"
        self._ring: deque[Pcm] = deque(maxlen=round((_CLIP_BEFORE + _CLIP_AFTER) * RATE / BLOCK))
        self._clip_in: int | None = None
        self._rested_at, self._spent = 0.0, 0.0
        self._tidied = 0.0

    @property
    def file(self) -> Path | None:
        return self._folder / "voice.jsonl" if self._folder else None

    # -- writing ------------------------------------------------------------------------------

    def note(self, kind: str, **facts: Any) -> None:
        """One line. `t` counts seconds within this run of NEXUS, for the time between two lines."""
        if self.file is None:
            return
        line = {"at": datetime.now(UTC).isoformat(timespec="milliseconds"), "t": round(self._clock(), 3)}
        line |= {"run": self._run, "kind": kind} | {name: value for name, value in facts.items() if value is not None}
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with self.file.open("a", encoding="utf-8") as lines:
                lines.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            log.warning("The flight recorder of the voice could not write", exc_info=True)
        if self._clock() - self._tidied > 3600:
            self.tidy()

    def said(self, text: str) -> dict[str, Any]:
        """What may be written about a sentence: how many words it had, and the words only in a trial."""
        return {"words": len(text.split())} | ({"text": text} if self._trial() else {})

    # -- sound, in a trial only ---------------------------------------------------------------

    def sound(self, block: Pcm) -> None:
        """The last three seconds of the room are held in memory while a trial runs, and nowhere else."""
        if not self._trial():
            self._ring.clear()
            self._clip_in = None
            return
        self._ring.append(block)
        if self._clip_in is not None:
            self._clip_in -= 1
            if self._clip_in <= 0:
                self._clip_in = None
                self._write_clip()

    def clip(self) -> None:
        """NEXUS was called: keep the sound around this moment, so that a person can hear what it took for a call."""
        if self._trial() and self.file is not None:
            self._clip_in = round(_CLIP_AFTER * RATE / BLOCK)

    def _write_clip(self) -> None:
        assert self._folder is not None
        name = f"call-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.wav"
        try:
            (self._folder / "clips").mkdir(parents=True, exist_ok=True)
            with wave.open(str(self._folder / "clips" / name), "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(RATE)
                file.writeframes(np.concatenate(list(self._ring)).astype(np.int16).tobytes())
        except OSError:
            log.warning("A clip of a call could not be written", exc_info=True)
            return
        self.note("clip", file=name)

    # -- what NEXUS costs while nobody speaks to it -------------------------------------------

    def rest(self) -> None:
        """Called while NEXUS sleeps. Once a minute, the processor time and the memory of NEXUS and what it started."""
        now = self._clock()
        if now - self._rested_at < _REST_EVERY:
            return
        spent, memory, count = 0.0, 0, 0
        try:
            own = psutil.Process()
            for process in (own, *own.children(recursive=True)):
                with contextlib.suppress(psutil.Error):
                    times = process.cpu_times()
                    spent += times.user + times.system
                    memory += process.memory_info().rss
                    count += 1
        except psutil.Error:
            return
        if self._rested_at and now > self._rested_at:
            share = 100 * max(0.0, spent - self._spent) / (now - self._rested_at)
            self.note("rest", cpu=round(share, 2), memory_mb=round(memory / 2**20), processes=count)
        self._rested_at, self._spent = now, spent

    # -- letting go ---------------------------------------------------------------------------

    def tidy(self, now: datetime | None = None) -> None:
        """Lines and clips older than a week are removed."""
        self._tidied = self._clock()
        if self.file is None or self._folder is None:
            return
        oldest = ((now or datetime.now(UTC)) - KEPT).isoformat(timespec="milliseconds")
        try:
            if self.file.exists():
                lines = self.file.read_text(encoding="utf-8").splitlines()
                kept = [line for line in lines if _at(line) >= oldest]
                if len(kept) != len(lines):
                    self.file.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
            for clip in (self._folder / "clips").glob("call-*.wav"):
                if datetime.fromtimestamp(clip.stat().st_mtime, UTC).isoformat() < oldest:
                    clip.unlink()
        except OSError:
            log.warning("The flight recorder of the voice could not be tidied", exc_info=True)


def _at(line: str) -> str:
    try:
        return str(json.loads(line).get("at", ""))
    except ValueError:
        return ""


def read(file: Path | None, since: datetime | None = None) -> list[dict[str, Any]]:
    """The lines of the recorder, oldest first. A line that is not whole is passed over."""
    if file is None or not file.exists():
        return []
    oldest = since.isoformat(timespec="milliseconds") if since else ""
    found = []
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and str(event.get("at", "")) >= oldest:
            found.append(event)
    return found
