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
    SEND = "send"  # a file, to the user's own phone
    DELETE = "delete"
    ORGANISE = "organise"
    REMEMBER = "remember"
    FORGET = "forget"
    RECALL = "recall"
    REVIEW = "review"
    REMIND = "remind"
    UNREMIND = "unremind"  # a reminder is taken back
    UNDO = "undo"
    REPEAT = "repeat"
    CANCEL = "cancel"
    HELP = "help"
    EXPLAIN = "explain"
    BRIEF = "brief"
    CONTROL = "control"
    GREET = "greet"
    SEARCH = "search"  # on the web, or on one website
    PLAY = "play"  # music or a video, by its name
    MEDIA = "media"  # what plays right now: pause it, skip it
    VOLUME = "volume"
    POWER = "power"  # the computer itself: shut down, restart, sleep, lock
    SWITCH = "switch"  # its colours, its radios, how bright the screen is
    LOOK = "look"  # what is on the screen
    MAIL = "mail"  # what came by e-mail
    AGENDA = "agenda"  # what is planned
    WEATHER = "weather"
    RECKON = "reckon"  # a sum, or the days until a date
    ALLOW = "allow"  # a switch of NEXUS that the user turns on in so many words
    ABOUT = "about"  # NEXUS itself: its model, its microphone, its version
    REST = "rest"


class Kind(StrEnum):
    PROJECT = "project"
    SERVICE = "service"
    TASK = "task"
    APP = "app"
    PATH = "path"
    ADDRESS = "address"
    SITE = "site"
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
    # What is planned and comes after it: “remind me an hour before the exam”.
    before: str | None = None
    # The program to do it with: "open YouTube in Firefox".
    using: Target | None = None
    source: str = ""


Reason = Literal[
    "no_action",
    "no_target",
    "unknown_target",
    "ambiguous",
    "no_project",
    "impossible",
    "bare",  # a name, without a word about what to do with it
    "unsure",  # an order that was probably heard: it is asked back
    "undefined",  # "my portfolio": something of the user's that NEXUS has not been told about
    "nowhere",  # "there", before any place was mentioned
    "missing",  # a program that exists and is not installed here
    "no_song",  # "play some music": which?
]


class Unclear(Model):
    """A part of the sentence that was not acted on. It is always shown, never dropped."""

    source: str
    reason: Reason
    options: tuple[Target, ...] = ()
    detail: str = ""
    # What was asked for, as far as it was understood. An answer from the user completes it.
    goal: Goal | None = None


class Schedule(Model):
    """Fixed times on chosen days, a steady interval, or once on one day."""

    kind: Literal["schedule"] = "schedule"
    # The one day of “open Spotify tomorrow at 8”. It is over after that.
    on: str = Field(default="", pattern=r"^$|^\d{4}-\d{2}-\d{2}$")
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
    # So many orders were made one: “open Chrome and go to YouTube” is one page in that browser.
    merged: int = 0
    # Words with a meaning that no rule used. With any of them, the reading may miss the point.
    doubt: tuple[str, ...] = ()
    # "Don't open it": what must not be done.
    refused: tuple[Goal, ...] = ()
    by: Literal["grammar", "model"] = "grammar"
