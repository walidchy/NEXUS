"""What the flight recorder of the voice says, in numbers: calls nobody followed up, time per stage, cost at rest."""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

# Up to 0.7 the hearing called a sentence finished after this much silence. It was part of every wait for an answer.
# Since then each line says itself how long NEXUS waited.
ENDPOINT_MS = 600
_AWAKE = {"listening", "hearing", "thinking", "speaking"}
_WINDOW_WITHIN, _SOUND_WITHIN = 3.0, 5.0  # seconds after a call in which its window and its first sound count
# Whoever waits longer than this, in milliseconds, waits for work to be done, and not for an answer.
_TOO_LONG = 20_000


def spread(values: Sequence[float]) -> dict[str, float | int] | None:
    """The middle value and the one that only one in twenty is slower than. None when nothing was measured."""
    if not values:
        return None
    ordered = sorted(values)

    def at(share: float) -> float:
        return round(ordered[min(len(ordered) - 1, math.ceil(share * len(ordered)) - 1)])

    return {"p50": at(0.5), "p95": at(0.95), "n": len(ordered)}


def summary(events: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Numbers for a report. A call that no request followed is where a false activation would be."""
    runs: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        runs.setdefault(str(event.get("run", "")), []).append(event)
    seconds = {"awake": 0.0, "resting": 0.0, "off": 0.0}
    calls: Counter[str] = Counter()
    why: Counter[str] = Counter()
    to_window: list[float] = []
    to_sound: list[float] = []
    to_text: list[float] = []
    to_reply: list[float] = []
    to_voice: list[float] = []
    read_seconds, sentences, paused, to_nexus, summons, spoken = 0.0, 0, 0, 0, 0, 0
    rest: list[dict[str, Any]] = []
    for run in runs.values():
        mode, last = "off", None
        for index, event in enumerate(run):
            kind, now = event.get("kind"), float(event.get("t", 0.0))
            if last is not None and now >= last:
                seconds["awake" if mode in _AWAKE else "resting" if mode == "sleeping" else "off"] += now - last
            last = now
            later = run[index + 1 :]
            if kind == "mode":
                mode = str(event.get("to", mode))
            elif kind == "summon":
                summons += 1
            elif kind == "audio" and event.get("kind_of") == "speech":
                spoken += 1
            elif kind == "rest":
                rest.append(event)
            elif kind == "call":
                if not event.get("taken"):
                    calls["dropped"] += 1
                    continue
                calls["all"] += 1
                calls[str(event.get("by", "phrase"))] += 1
                calls["with_request" if _followed(later) else "without_request"] += 1
                if (window := _next(later, "summon", now, _WINDOW_WITHIN)) is not None:
                    to_window.append(window)
                if (sound := _next(later, "audio", now, _SOUND_WITHIN)) is not None:
                    to_sound.append(sound)
            elif kind == "heard":
                sentences += 1
                read_seconds += float(event.get("seconds", 0.0))
                paused += int(event.get("pieces", 1)) > 1
                text = float(event.get("waited_ms", ENDPOINT_MS + float(event.get("read_ms", 0.0))))
                to_text.append(text)
                turn = _until(later, "heard")
                decided = next((item for item in turn if item.get("kind") == "decision"), None)
                if decided is None:
                    continue
                why[("to NEXUS: " if decided.get("to_nexus") else "not to NEXUS: ") + str(decided.get("why", "?"))] += 1
                if not decided.get("to_nexus"):
                    continue
                to_nexus += 1
                for wanted, times in (("reply", to_reply), ("audio", to_voice)):
                    found = next(
                        (
                            item
                            for item in turn
                            if item.get("kind") == wanted and (wanted == "reply" or item.get("kind_of") == "speech")
                        ),
                        None,
                    )
                    if found is not None:
                        times.append(text + 1000 * (float(found.get("t", now)) - now))
    open_hours = (seconds["awake"] + seconds["resting"]) / 3600
    alone = calls["without_request"]
    return {
        "lines": sum(len(run) for run in runs.values()),
        "hours": {"resting": round(seconds["resting"] / 3600, 2), "awake": round(seconds["awake"] / 3600, 2)},
        "calls": {
            "all": calls["all"],
            "phrase": calls["phrase"],
            "claps": calls["claps"],
            "dropped": calls["dropped"],
            "with_request": calls["with_request"],
            "without_request": alone,
            "without_request_per_hour": round(alone / open_hours, 2) if open_hours >= 0.05 else None,
        },
        "windows": summons,
        "spoken": spoken,
        "heard": {
            "sentences": sentences,
            "seconds": round(read_seconds, 1),
            "paused": paused,
            "to_nexus": to_nexus,
            "why": dict(why.most_common()),
        },
        "latency_ms": {
            "call_to_window": spread(to_window),
            "call_to_sound": spread(to_sound),
            # The silence that ends a sentence is in it, and the reading.
            "speech_end_to_text": spread(to_text),
            "speech_end_to_reply": spread(to_reply),
            "speech_end_to_voice": spread(to_voice),
        },
        "rest": {
            "readings": len(rest),
            "cpu": round(sum(float(item.get("cpu", 0)) for item in rest) / len(rest), 2) if rest else None,
            "cpu_max": max((float(item.get("cpu", 0)) for item in rest), default=None),
            "memory_mb": round(sum(float(item.get("memory_mb", 0)) for item in rest) / len(rest)) if rest else None,
        },
    }


def turns(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every sentence that was answered aloud, oldest first, and where its time went, in milliseconds: until NEXUS was sure
    that it had ended, reading it, thinking, and making the voice. `cpu` is how busy the processor was."""
    runs: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        runs.setdefault(str(event.get("run", "")), []).append(event)
    found = []
    for run in runs.values():
        for index, heard in enumerate(run):
            if heard.get("kind") != "heard":
                continue
            turn = _until(run[index + 1 :], "heard")
            decided = next((item for item in turn if item.get("kind") == "decision"), None)
            spoken = next(
                (item for item in turn if item.get("kind") == "audio" and item.get("kind_of") == "speech"), None
            )
            if not (decided and decided.get("to_nexus") and spoken) or "made_ms" not in spoken:
                continue
            read = float(heard.get("read_ms") or 0)
            made = float(spoken["made_ms"])
            answered = 1000 * (float(spoken.get("t", 0)) - float(decided.get("t", 0)))
            if answered > _TOO_LONG:
                continue  # it worked on something, and said so at the end
            found.append(
                {
                    "ending": max(0.0, float(heard.get("waited_ms") or 0) - read),
                    "reading": read,
                    "thinking": max(0.0, answered - made),
                    "voice": made,
                    "cpu": heard.get("cpu"),
                }
            )
    return found


def _until(later: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    """What follows, up to the next line of this kind: one turn of the conversation."""
    end = next((index for index, item in enumerate(later) if item.get("kind") == kind), len(later))
    return later[:end]


def _followed(later: list[dict[str, Any]]) -> bool:
    """Whether a request came after this call, before NEXUS went to rest or was called again."""
    for item in later:
        if item.get("kind") == "call" and item.get("taken"):
            return False
        if item.get("kind") == "mode" and item.get("to") in {"sleeping", "off"}:
            return False
        if item.get("kind") == "decision" and item.get("to_nexus") and item.get("did") != "greeting":
            return True
    return False


def _next(later: list[dict[str, Any]], kind: str, since: float, within: float) -> float | None:
    """Milliseconds until the next line of this kind, if it belongs to the call: soon, and before any sentence."""
    for item in later:
        gap = float(item.get("t", since)) - since
        if gap > within or item.get("kind") == "heard":
            return None
        if item.get("kind") == kind:
            return 1000 * gap
    return None


def written(found: dict[str, Any], processes: dict[str, int] | None = None) -> str:
    """The report as a person reads it."""
    calls, heard, hours = found["calls"], found["heard"], found["hours"]

    def time(name: str, label: str) -> str:
        values = found["latency_ms"][name]
        return f"  {label}: " + (
            f"{values['p50']} ms in the middle, {values['p95']} ms at the slow end ({values['n']} times)"
            if values
            else "not measured yet"
        )

    rate = calls["without_request_per_hour"]
    lines = [
        f"Microphone open for {hours['resting']} h at rest and {hours['awake']} h awake.",
        f"Calls: {calls['all']} ({calls['phrase']} by its name, {calls['claps']} by claps). "
        f"{calls['dropped']} more came too soon after another and were let go.",
        f"  {calls['with_request']} were followed by a request, {calls['without_request']} by none"
        + (f": {rate} an hour. A false activation is one of these." if rate is not None else "."),
        f"The window came up {found['windows']} times, and NEXUS spoke {found['spoken']} times.",
        f"Sentences read: {heard['sentences']} ({heard['seconds']} s of sound), {heard['to_nexus']} of them taken for NEXUS. "
        f"{heard['paused']} had a pause in the middle.",
        *[f"  {count} x {reason}" for reason, count in heard["why"].items()],
        "Time:",
        time("call_to_window", "from a call to the window"),
        time("call_to_sound", "from a call to the first sound"),
        time("speech_end_to_text", "from the end of a sentence to its words"),
        time("speech_end_to_reply", "from the end of a sentence to the answer being ready"),
        time("speech_end_to_voice", "from the end of a sentence to the first word aloud"),
    ]
    rest = found["rest"]
    lines.append(
        f"At rest: {rest['cpu']}% of one processor core on average, {rest['cpu_max']}% at most, "
        f"{rest['memory_mb']} MB ({rest['readings']} readings)."
        if rest["readings"]
        else "At rest: not measured yet. It takes two minutes of rest."
    )
    if processes is not None:
        lines.append("Processes now: " + ", ".join(f"{count} {name}" for name, count in processes.items()) + ".")
    return "\n".join(lines)
