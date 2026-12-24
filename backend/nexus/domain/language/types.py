"""What a sentence can mean. Everything after this point works on these types, never on text."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Language(StrEnum):
    ENGLISH = "en"
    FRENCH = "fr"
    DARIJA = "ary"


class Verb(StrEnum):
    PREPARE = "prepare"
    CHECK = "check"
    START = "start"
    STOP = "stop"
    RESTART = "restart"
    OPEN = "open"
    FIND = "find"
    ASK = "ask"
    REPORT = "report"
    LIST = "list"
    CREATE = "create"
    MOVE = "move"
    DELETE = "delete"
    ORGANISE = "organise"
    REMEMBER = "remember"
    FORGET = "forget"
    RECALL = "recall"
    REVIEW = "review"
    REMIND = "remind"
    UNDO = "undo"
    REPEAT = "repeat"
    CANCEL = "cancel"
    HELP = "help"
    EXPLAIN = "explain"
    BRIEF = "brief"
    CONTROL = "control"
    GREET = "greet"


class Kind(StrEnum):
    PROJECT = "project"
    SERVICE = "service"
    TASK = "task"
    APP = "app"
    PATH = "path"
    ADDRESS = "address"
    PROCESS = "process"
    PORT = "port"
    MACHINE = "machine"
    EVERYTHING = "everything"


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Target(Model):
    """Something the user named, already matched to a thing that exists."""

    kind: Kind
    id: str
    label: str


class Goal(Model):
    verb: Verb
    target: Target | None = None
    project: str | None = None
    text: str | None = None
    destination: str | None = None
    minutes: float | None = None
    source: str = ""


class Unclear(Model):
    """A part of the sentence that was not acted on. It is always shown, never dropped."""

    source: str
    reason: Literal["no_action", "no_target", "unknown_target", "ambiguous", "no_project", "impossible"]
    options: tuple[Target, ...] = ()
    detail: str = ""


class Schedule(Model):
    """Fixed times on chosen days, or a steady interval."""

    kind: Literal["schedule"] = "schedule"
    days: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)
    at: tuple[str, ...] = ()
    every_minutes: int | None = Field(default=None, ge=1, le=24 * 60)


class Threshold(Model):
    """A machine reading that stays past a limit for a while."""

    kind: Literal["threshold"] = "threshold"
    metric: Literal["cpu", "memory", "disk", "battery"]
    above: bool = True
    value: float = Field(ge=0, le=100)
    hold_seconds: int = Field(default=60, ge=0, le=3600)


Trigger = Annotated[Schedule | Threshold, Field(discriminator="kind")]


class Understanding(Model):
    text: str
    language: Language
    goals: tuple[Goal, ...] = ()
    unclear: tuple[Unclear, ...] = ()
    trigger: Trigger | None = None
    by: Literal["grammar", "model"] = "grammar"
