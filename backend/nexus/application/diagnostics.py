"""What is working and what is not, in one look, and a report that is safe to send to somebody.

Everything here is read from the parts themselves at the moment it is asked. Nothing is kept, and the
report never holds a secret, a name of a person, or the place of the home folder.
"""

import asyncio
import contextlib
import getpass
import logging
import platform
import re
import socket
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from nexus import __version__
from nexus.infrastructure import hardware, llama, sound
from nexus.providers.local import LocalModel
from nexus.security.redaction import redact
from nexus.voice import recorder
from nexus.voice import report as voice_report
from nexus.voice.engine import PEOPLE

if TYPE_CHECKING:
    from nexus.bootstrap import Nexus

State = Literal["ok", "warn", "bad", "off"]

_STARTED = time.monotonic()
_KEPT_ERRORS = 60
# From this share of the processor on it is worth saying who takes it.
_BUSY = 25.0
_LOG_LINES = 400
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# The folder of any user, also in the short form Windows gives to long names: C:\\Users\\WALIDC~1.
_HOMES = re.compile(r"(?i)\b[a-z]:[\\/]+users[\\/]+[^\\/:*?\"<>|\s]+|/(?:home|Users)/[^/\s:]+")
_ADDRESS = re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b")


class Recent(logging.Handler):
    """The last warnings and errors, in memory, so they can be shown without reading a file."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.records: deque[dict[str, str]] = deque(maxlen=_KEPT_ERRORS)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                message = f"{message} ({type(record.exc_info[1]).__name__}: {record.exc_info[1]})"
            self.records.append(
                {
                    "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="seconds"),
                    "level": record.levelname.lower(),
                    "source": record.name,
                    "message": sanitize(message)[:600],
                }
            )
        except Exception:  # a log line that cannot be kept must never stop the program
            self.handleError(record)


recent = Recent()


def watch() -> None:
    """Begin to keep warnings and errors. Safe to call more than once."""
    root = logging.getLogger()
    if recent not in root.handlers:
        root.addHandler(recent)


def _own_names() -> list[tuple[re.Pattern[str], str]]:
    """What would tell a reader who and where the user is."""
    found: list[tuple[re.Pattern[str], str]] = []
    home = str(Path.home())
    for spelling in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if len(spelling) > 3:
            found.append((re.compile(re.escape(spelling), re.IGNORECASE), "~"))
    names: list[tuple[str, str]] = []
    with contextlib.suppress(KeyError, OSError):
        names.append((getpass.getuser(), "<user>"))
    known = socket.gethostname()  # and on a Mac as “….local” in its own network
    names += [(name, "<computer>") for name in {hardware.name(), known, known.removesuffix(".local")}]
    for name, label in names:
        # A short or ordinary word as a name would blank out half of every sentence.
        if len(name) >= 4 and name.lower() not in {"root", "user", "admin", "home", "nexus", "localhost"}:
            found.append((re.compile(rf"(?<![\w]){re.escape(name)}(?![\w])", re.IGNORECASE), label))
    return found


def sanitize(text: str) -> str:
    """Without secrets, without the home folder, the user, the computer, mail addresses or network addresses."""
    text = str(redact(text))
    for pattern, label in _own_names():
        text = pattern.sub(label, text)
    text = _HOMES.sub("~", text)
    return _ADDRESS.sub("<address>", _EMAIL.sub("<email>", text))


def _who_speaks(app: "Nexus") -> str:
    english, others = app.voice.who("en"), app.voice.who("fr")
    named = {person.id: person.name for person in PEOPLE}
    return named[english] if english == others else f"{named[english]} for English, {named[others]} for the rest"


def _part(id: str, name: str, state: State, detail: str) -> dict[str, str]:
    return {"id": id, "name": name, "state": state, "detail": detail}


async def report(app: "Nexus") -> dict[str, Any]:
    """The state of every part, the last order and its result, recent errors, and what the computer has left."""
    settings = app.settings.current
    voice, view = app.voice.status(), app.assistant.view
    native = sound.available()
    parts = [_part("backend", "Service", "ok", f"NEXUS {__version__}, Python {platform.python_version()}")]

    try:
        revision, head = app.database.revision(), app.database.head()
        audit = app.audit.verify()
        fine = revision == head and audit.intact
        detail = f"schema {revision}, sealed log of {audit.entries} entries " + ("intact" if audit.intact else "BROKEN")
        parts.append(_part("database", "Database and sealed log", "ok" if fine else "bad", detail))
    except Exception as error:
        parts.append(_part("database", "Database and sealed log", "bad", sanitize(str(error))))

    if not settings.voice.microphone:
        parts.append(_part("microphone", "Microphone", "off", "Turned off in Settings"))
    elif view.problem:
        parts.append(_part("microphone", "Microphone", "bad", sanitize(view.problem)))
    elif not native:
        parts.append(
            _part("microphone", "Microphone", "warn", "The service has no sound device. The window uses its own.")
        )
    else:
        open_ = "open" if view.microphone else "closed until NEXUS is called"
        parts.append(_part("microphone", "Microphone", "ok", f"{open_}, {view.mode.value}"))

    heads = app.voice.wake_heads() if settings.voice.wake_word else []
    ways = [name for name, on in (("phrase", settings.voice.wake_word), ("two claps", settings.voice.claps)) if on]
    if not ways:
        parts.append(_part("wake", "Waking by voice", "off", "Neither the wake phrase nor the claps are turned on"))
    elif settings.voice.wake_word and not heads:
        parts.append(_part("wake", "Waking by voice", "bad", "The wake phrase detector is not part of this build"))
    elif not settings.voice.microphone:
        parts.append(_part("wake", "Waking by voice", "warn", f"{', '.join(ways)}: needs the microphone"))
    else:
        phrases = ", ".join(settings.voice.phrases) if settings.voice.wake_word else ""
        parts.append(
            _part(
                "wake",
                "Waking by voice",
                "ok",
                " and ".join(filter(None, [phrases, "two claps" * settings.voice.claps])),
            )
        )

    if not voice["available"]:
        parts.append(_part("hearing", "Speech recognition", "bad", "The speech library is missing from this build"))
        parts.append(_part("speech", "Text to speech", "bad", "The speech library is missing from this build"))
    else:
        loaded = "in memory" if app.voice.loaded else "on disk, loaded when needed"
        parts.append(
            _part("hearing", "Speech recognition", "ok", f"{app.voice.hearing.called}, {loaded}")
            if voice["ears"]
            else _part("hearing", "Speech recognition", "warn", "Not downloaded yet. Get it in Settings, under Voice.")
        )
        parts.append(
            _part("speech", "Text to speech", "ok", _who_speaks(app))
            if voice["voice"]
            else _part("speech", "Text to speech", "warn", "Not downloaded yet. Get it in Settings, under Voice.")
        )

    try:
        mind = await app.mind.status()
        if mind["provider"] == "none":
            parts.append(_part("model", "Language model", "off", "None chosen. Orders work without one."))
        else:
            state: State = "ok" if mind["ready"] else "warn"
            where = "on this computer" if mind["private"] else "online"
            parts.append(
                _part(
                    "model",
                    "Language model",
                    state,
                    f"{mind['label']}, {where}, {'ready' if mind['ready'] else 'not ready'}",
                )
            )
    except Exception as error:
        parts.append(_part("model", "Language model", "bad", sanitize(str(error))))

    phone = app.phone.view
    paired = f"{len(phone.phones)} phone{'s' * (len(phone.phones) != 1)} paired"
    if not phone.enabled:
        parts.append(_part("phone", "Phone Link", "off", f"Off: nothing listens on the network. {paired}"))
    elif phone.state == "on":
        watching = sum(1 for row in phone.phones if row.connected)
        known = "by its router" if phone.exact else "by its range of addresses only"
        parts.append(
            _part(
                "phone",
                "Phone Link",
                "ok",
                f"Open on {phone.card}, a network known {known}. {paired}, {watching} watching",
            )
        )
    else:
        # On a network that is not the user's own it is closed on purpose. That is no fault.
        state = "warn" if phone.state in {"port", "identity"} else "off"
        parts.append(_part("phone", "Phone Link", state, f"Closed. {phone.problem} {paired}"))

    active = app.runner.active
    programs = sum(1 for run in app.supervisor.runs if run.view().state == "running")
    parts.append(
        _part(
            "engine",
            "Execution engine",
            "ok",
            f"{len(active)} plan{'s' * (len(active) != 1)} running, {programs} program{'s' * (programs != 1)} supervised, phase {app.operator.lifecycle.phase}",
        )
    )

    last = None
    if plans := app.plans.recent(1):
        plan = plans[0]
        last = {
            "request": sanitize(plan.request),
            "state": str(plan.state.value),
            "reply": sanitize(plan.reply),
            "by": plan.origin.by,
            "channel": plan.origin.channel,
            "created_at": plan.created_at,
            "finished_at": plan.finished_at,
            "steps": [
                {
                    "title": sanitize(step.title),
                    "tool": step.tool,
                    "state": str(step.state.value),
                    # Whether the step was looked at again after it ran. Without that it is done, not verified.
                    "checked": bool(step.evidence),
                }
                for step in plan.steps
            ],
        }

    vitals, own = app.monitor.latest, await asyncio.to_thread(app.monitor.machine.own)
    timing = await app.monitor.answers() if app.monitor.answers else None
    heard = await asyncio.to_thread(recorder.read, app.recorder.file)
    return {
        "hardware": await asyncio.to_thread(hardware.probe),
        "processes": await asyncio.to_thread(hardware.processes),
        "brain": await _brain(app),
        "timing": timing.model_dump() if timing else None,
        "voice": {
            **voice_report.summary(heard),
            # Until when the words NEXUS hears are written down too. Empty when they are not.
            "kept_until": until if recorder.heard_is_kept(until := settings.keep_heard_until) else "",
        },
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "version": __version__,
        "system": hardware.system(),
        "uptime_seconds": round(time.monotonic() - _STARTED),
        "parts": parts,
        "last": last,
        "errors": list(recent.records)[::-1],
        "usage": {
            "cpu": vitals.cpu,
            "memory": vitals.memory,
            "memory_used": vitals.memory_used,
            "memory_total": vitals.memory_total,
            # All of NEXUS, and a share of the whole processor like the line above it.
            "nexus_cpu": round(sum(part.cpu for part in own), 1),
            "nexus_memory": sum(part.memory_bytes for part in own),
            "nexus": [part.model_dump() for part in own],
            "busiest": [row.model_dump() for row in timing.taking[:4]] if timing and vitals.cpu >= _BUSY else [],
        },
    }


async def _brain(app: "Nexus") -> dict[str, Any]:
    """Which model thinks, and how the tasks it carried out in the last seven days went."""
    status = await app.mind.status()
    since = (datetime.now(UTC) - timedelta(days=7)).isoformat(timespec="seconds")
    tasks = [entry.body for entry in app.audit.read(limit=500, kind="task.finished", since=since)]
    here = app.mind.model if isinstance(app.mind.model, LocalModel) else None
    return {
        "model": status["label"],
        "private": status["private"],
        # Tokens a second, written and read, and how many threads of the processor it is given for each.
        "speed": await here.speed() if here else None,
        "threads": llama.threads(hardware.cores()) if here else None,
        "suited": status["suited"]["pack"],
        "tasks": len(tasks),
        "completed": sum(task.get("state") == "completed" for task in tasks),
        "first_ms": voice_report.spread([task["first_ms"] for task in tasks if task.get("first_ms") is not None]),
        "took_ms": voice_report.spread([task["took_ms"] for task in tasks if task.get("took_ms") is not None]),
        "tools": sum(int(task.get("tools") or 0) for task in tasks),
    }


def _brain_written(brain: dict[str, Any]) -> list[str]:
    where = "on this computer" if brain["private"] else "a service: what it is asked leaves this computer"
    lines = [f"{brain['model']} ({where}). The built-in model that fits this computer: {brain['suited']}."]
    if brain["threads"]:
        writing, reading = brain["threads"]
        lines.append(f"It writes with {writing} threads of the processor and reads with {reading}.")
    if brain["speed"]:
        wrote, read = brain["speed"]
        lines.append(f"Since it was started last it wrote {wrote:.1f} tokens a second, and read {read:.0f}.")
    if not brain["tasks"]:
        return [*lines, "No task was given to a model yet."]
    first, took = brain["first_ms"], brain["took_ms"]
    lines.append(f"{brain['tasks']} tasks, {brain['completed']} completed, {brain['tools']} tools used.")
    if first:
        lines.append(f"First word after {first['p50']} ms (median), {first['p95']} ms (95th).")
    if took:
        lines.append(f"Whole task: {took['p50']} ms (median), {took['p95']} ms (95th).")
    return lines


def _usage_written(usage: dict[str, Any]) -> list[str]:
    """What the computer and NEXUS take, and who else is at work when there is much of it."""
    megabytes = 1024 * 1024
    lines = [
        f"processor {usage['cpu']:.0f}%, memory {usage['memory']:.0f}% of {usage['memory_total'] / megabytes / 1024:.1f} GB",
        f"NEXUS itself: processor {usage['nexus_cpu']:.1f}%, memory {usage['nexus_memory'] / megabytes:.0f} MB",
    ]
    lines += [
        f"  {part['part']}: processor {part['cpu']:.1f}%, memory {part['memory_bytes'] / megabytes:.0f} MB"
        for part in usage["nexus"]
    ]
    if usage["busiest"]:
        lines.append("busiest now: " + ", ".join(f"{row['name']} {row['cpu']:.0f}%" for row in usage["busiest"]))
    return lines


def _timing_written(timing: dict[str, Any] | None) -> list[str]:
    """Where the time of the last answers went, and what is to blame for it."""
    if not timing:
        return ["Not measured."]
    lines = [timing["text"]]
    if timing["stages"]:
        took = ", ".join(f"{stage['id']} {stage['ms']} ms" for stage in timing["stages"])
        lines.append(f"The middle of {timing['turns']} answers: {took}. In all {timing['total_ms']} ms.")
    if timing["journey_ms"] is not None:
        lines.append(f"To the service and back: {timing['journey_ms']} ms. Lost in the last hour: {timing['lost']}.")
    if timing["busy"] is not None:
        lines.append(f"The processor was {timing['busy']}% busy during these answers.")
    return lines


def written(found: dict[str, Any], log: Path) -> str:
    """The report as plain text, followed by the end of the log. Sanitised once more as a whole."""
    lines = [
        f"NEXUS {found['version']} diagnostics, {found['at']}",
        f"{found['system']}, running for {found['uptime_seconds']} s",
        "",
        "PARTS",
        *(f"  [{part['state']:>4}] {part['name']}: {part['detail']}" for part in found["parts"]),
        "",
        "COMPUTER",
        *(f"  {line}" for line in _usage_written(found["usage"])),
        *(f"  {line}" for line in hardware.written(found["hardware"]).splitlines()),
        "",
        "WHERE THE TIME OF AN ANSWER GOES (the last day)",
        *(f"  {line}" for line in _timing_written(found["timing"])),
        "",
        "BRAIN (the last seven days)",
        *(f"  {line}" for line in _brain_written(found["brain"])),
        "",
        "VOICE, FROM ITS FLIGHT RECORDER (the last seven days)",
        *(f"  {line}" for line in voice_report.written(found["voice"], found["processes"]).splitlines()),
        "",
        "LAST ORDER",
    ]
    if last := found["last"]:
        lines += [
            f"  “{last['request']}” ({last['channel']}, read by the {last['by']})",
            f"  {last['state']}: {last['reply']}",
        ]
        lines += [f"    {step['state']:>9}  {step['tool']}  {step['title']}" for step in last["steps"]]
    else:
        lines.append("  none yet")
    lines += ["", "RECENT WARNINGS AND ERRORS"]
    lines += [
        f"  {error['at']} {error['level']} {error['source']}: {error['message']}" for error in found["errors"]
    ] or ["  none"]
    lines += ["", f"END OF THE LOG (last {_LOG_LINES} lines)"]
    try:
        with log.open(encoding="utf-8", errors="replace") as file:
            lines += [line.rstrip("\n") for line in deque(file, maxlen=_LOG_LINES)]
    except OSError:
        lines.append("  no log file")
    return sanitize("\n".join(lines)) + "\n"


def export(found: dict[str, Any], log: Path, folder: Path) -> Path:
    """Write the report where the user will find it, and say where."""
    folder.mkdir(parents=True, exist_ok=True)
    moment = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"NEXUS-diagnostics-{moment}.txt"
    target.write_text(written(found, log), encoding="utf-8")
    # The lines of the flight recorder go with it: they are what the numbers above were counted from.
    lines = log.with_name("voice.jsonl")
    if lines.exists():
        cleaned = sanitize(lines.read_text(encoding="utf-8", errors="replace"))
        (folder / f"NEXUS-voice-{moment}.jsonl").write_text(cleaned, encoding="utf-8")
    return target
