"""Automations as graphs: what may start them, what they do, and in which order."""

import fnmatch
from datetime import datetime, timedelta
from itertools import groupby
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nexus.domain.language.types import Goal, Language, Schedule, Threshold, Understanding, Verb

MIN_INTERVAL = timedelta(seconds=30)
# A computer that was asleep at nine still gets its nine o'clock run, unless it is much later.
GRACE = timedelta(hours=1)


class AutomationError(Exception):
    """Why an automation cannot be saved or turned on."""


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Manual(_Config):
    kind: Literal["manual"] = "manual"


class FileChange(_Config):
    kind: Literal["file_change"] = "file_change"
    folder: str = Field(min_length=1, max_length=1000)
    pattern: str = Field(default="*", max_length=100)

    def matches(self, name: str) -> bool:
        return fnmatch.fnmatch(name.casefold(), self.pattern.casefold())


class SystemEvent(_Config):
    kind: Literal["event"] = "event"
    event: Literal["program_stopped", "plan_failed", "nexus_started"]


Starter = Annotated[Manual | Schedule | Threshold | FileChange | SystemEvent, Field(discriminator="kind")]


class TriggerNode(_Config):
    starts: Starter


class CommandNode(_Config):
    command: str = Field(min_length=1, max_length=500)
    retries: int = Field(default=0, ge=0, le=5)
    timeout_seconds: int = Field(default=600, ge=5, le=6 * 3600)
    on_failure: Literal["stop", "continue"] = "stop"


class ConditionNode(_Config):
    reading: Literal["cpu", "memory", "disk", "battery"]
    above: bool = True
    value: float = Field(ge=0, le=100)

    def holds(self, reading: float | None) -> bool:
        if reading is None:
            return False
        return reading > self.value if self.above else reading < self.value


class BriefingNode(_Config):
    language: Literal["en", "fr", "ary"] = "en"


class NotifyNode(_Config):
    text: str = Field(min_length=1, max_length=300)


CONFIGS: dict[str, type[_Config]] = {
    "trigger": TriggerNode,
    "command": CommandNode,
    "condition": ConditionNode,
    "briefing": BriefingNode,
    "notify": NotifyNode,
}


class Node(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_-]{1,24}$")
    kind: Literal["trigger", "command", "condition", "briefing", "notify"]
    label: str = Field(default="", max_length=160)
    config: dict[str, object] = Field(default_factory=dict)
    # "check", or "check:yes" and "check:no" after a condition.
    after: list[str] = Field(default_factory=list, max_length=12)
    x: float = 0
    y: float = 0

    @property
    def settings(self) -> _Config:
        return CONFIGS[self.kind].model_validate(self.config)

    @model_validator(mode="after")
    def _known_config(self) -> "Node":
        CONFIGS[self.kind].model_validate(self.config)
        return self


class Workflow(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    summary: str = Field(default="", max_length=500)
    nodes: list[Node] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def _is_a_graph(self) -> "Workflow":
        keys = [node.key for node in self.nodes]
        if len(set(keys)) != len(keys):
            raise ValueError("Two nodes have the same key.")
        kinds = {node.key: node.kind for node in self.nodes}
        if "trigger" not in kinds.values():
            raise ValueError("An automation needs something that starts it.")
        for node in self.nodes:
            if node.kind == "trigger" and node.after:
                raise ValueError("A trigger cannot follow another node.")
            if node.kind != "trigger" and not node.after:
                raise ValueError(f"“{node.label or node.key}” is not connected to anything.")
            for link in node.after:
                source, _, branch = link.partition(":")
                if source not in kinds:
                    raise ValueError(f"“{node.label or node.key}” follows a node that does not exist.")
                if bool(branch) != (kinds[source] == "condition") or branch not in {
                    "",
                    "yes",
                    "no",
                }:
                    raise ValueError("Only a condition has a yes and a no branch.")
        self.ordered()
        return self

    def ordered(self) -> list[Node]:
        """Every node after the ones it follows. Raises if the graph has a loop."""
        remaining = {node.key: {link.partition(":")[0] for link in node.after} for node in self.nodes}
        by_key = {node.key: node for node in self.nodes}
        result: list[Node] = []
        while remaining:
            free = [key for key, needs in remaining.items() if not needs & remaining.keys()]
            if not free:
                raise ValueError("The nodes follow each other in a circle.")
            for key in free:
                del remaining[key]
                result.append(by_key[key])
        return result

    def starters(self) -> list[tuple[str, Starter]]:
        return [
            (node.key, TriggerNode.model_validate(node.config).starts) for node in self.nodes if node.kind == "trigger"
        ]


def the_once(schedule: Schedule) -> datetime | None:
    """When something that is to happen a single time happens."""
    if not schedule.on or not schedule.at:
        return None
    return datetime.fromisoformat(f"{schedule.on}T{schedule.at[0]}").astimezone()


def next_time(schedule: Schedule, after: datetime) -> datetime | None:
    """The first run strictly after `after`, in the user's local time.

    Local wall-clock times are resolved day by day, so nine o'clock stays nine o'clock when the
    clocks change.
    """
    if schedule.on:
        return once if (once := the_once(schedule)) and once > after else None
    if schedule.every_minutes:
        return after + timedelta(minutes=schedule.every_minutes)
    if not schedule.at or not schedule.days:
        return None
    local = after.astimezone()
    for ahead in range(8):
        day = (local + timedelta(days=ahead)).date()
        if day.weekday() not in schedule.days:
            continue
        for moment in sorted(schedule.at):
            hour, minute = (int(part) for part in moment.split(":"))
            candidate = datetime(day.year, day.month, day.day, hour, minute).astimezone()
            if candidate > local:
                return candidate
    return None


def drafted(reading: Understanding, language: Language) -> Workflow | None:
    """The automation a sentence with a schedule asks for: its time, then what is to be done, in the order it was said.

    None when a part of the sentence was not understood: what would be left of it is not what was asked for.
    """
    if reading.trigger is None or reading.unclear or not reading.goals:
        return None
    parts: list[tuple[str, dict[str, object]]] = []
    for told, goals in groupby(reading.goals, key=lambda goal: goal.verb in _TOLD):
        if told:
            parts += [_telling(goal, language) for goal in goals]
        else:
            # Two goals may have been read from one order, which is given once.
            parts.append(("command", {"command": "; ".join(dict.fromkeys(goal.source for goal in goals))}))
    nodes = [Node(key="start", kind="trigger", config={"starts": reading.trigger.model_dump(mode="json")})]
    for number, (kind, config) in enumerate(parts, 1):
        step = {"key": f"step{number}", "kind": kind, "config": config, "after": [nodes[-1].key]}
        nodes.append(Node.model_validate(step))
    name = _capital("; ".join(dict.fromkeys(goal.source for goal in reading.goals)))
    return Workflow(name=name[:120], summary=reading.text[:500], nodes=nodes)


# These tell somebody something and do nothing else, so they are no command.
_TOLD = frozenset({Verb.BRIEF, Verb.REMIND})


def _telling(goal: Goal, language: Language) -> tuple[str, dict[str, object]]:
    if goal.verb is Verb.BRIEF:
        return "briefing", {"language": language.value}
    return "notify", {"text": _capital(goal.text or goal.source)[:300]}


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]
