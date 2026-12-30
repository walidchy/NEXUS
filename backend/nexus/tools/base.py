"""One tool is one command: typed input, a stated scope, an action and a way to check it.

A language model never runs anything by itself. It asks for a tool by name, with arguments, and the
request then takes the same road as a sentence from the user: the arguments are validated, the policy
decides, the runner acts and looks again, and the audit trail keeps it.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.security.policy import Scope

# The phone whose order is being carried out, by its id. “Send it to me” means that one.
ORDERED_BY: ContextVar[str] = ContextVar("ordered_by", default="")
# Whether the model at work reads long lists and texts without losing its way. The one that comes along holds eight
# thousand tokens, and is given the short ones.
ROOM: ContextVar[bool] = ContextVar("room_for_much", default=False)
# Which answer of the model is being carried out. All the steps it asks for in one answer were thought out before the first
# of them was done.
ROUND: ContextVar[int] = ContextVar("round_of_the_task", default=0)

if TYPE_CHECKING:
    from nexus.application.bus import Bus
    from nexus.application.day import Day
    from nexus.application.knowledge import Knowledge
    from nexus.application.memory import MemoryService
    from nexus.application.monitor import Monitor
    from nexus.application.reminders import Reminders
    from nexus.infrastructure.database.repositories import Projects
    from nexus.infrastructure.hands import Hands
    from nexus.infrastructure.hosts import Application, Host
    from nexus.infrastructure.shell import Shell
    from nexus.infrastructure.supervisor import Supervisor
    from nexus.infrastructure.vision import Vision
    from nexus.infrastructure.web import Web
    from nexus.providers import Mind
    from nexus.security import Places
    from nexus.settings import SettingsStore
    from nexus.tools.phone import Phones


class Params(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=4000)


class ToolError(Exception):
    """Something went wrong in a way the user can act on."""

    def __init__(self, message: str, hint: str | None = None, absent: bool = False) -> None:
        super().__init__(message)
        self.hint = hint
        # There is nothing by the name that was given: a slip of whoever named it, or a thing that is gone.
        self.absent = absent


class Fact(BaseModel):
    """A sentence for the reply, by key, so it is said in the language of the request."""

    key: str
    values: dict[str, Any] = Field(default_factory=dict)


class Outcome(BaseModel):
    summary: str
    facts: list[Fact] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    # What a model reads as the result, when one line is not enough. It is not stored.
    told: str = ""
    # What a model that can see is shown beside it: its kind and its data, in base 64. It is not stored either.
    picture: dict[str, str] | None = None
    # What `undo` needs. Its presence is what makes a step undoable.
    undo: dict[str, Any] | None = None


@dataclass
class Toolbox:
    """What tools may use. It is assembled once, in `bootstrap`."""

    bus: "Bus"
    host: "Host"
    supervisor: "Supervisor"
    projects: "Projects"
    monitor: "Monitor"
    memory: "MemoryService"
    knowledge: "Knowledge"
    reminders: "Reminders"
    settings: "SettingsStore"
    mind: "Mind"
    vision: "Vision"
    hands: "Hands"
    applications: "list[Application]"
    web: "Web"
    # The mailbox, the calendars and the weather.
    day: "Day"

    data_folder: Any = None
    # The phones that are paired, once they can be reached: see `tools/phone.py`.
    phones: "Phones | None" = None
    # What draws on the screen where the hands are about to be. Nothing, in a terminal.
    shell: "Shell | None" = None
    _places: "tuple[Any, Places] | None" = field(default=None, repr=False)

    @property
    def places(self) -> "Places":
        """Which folders are the user's. Each is followed to its real place, so it is made anew only after a change."""
        from nexus.security import Places

        chosen, projects = self.settings.current, self.projects.paths()
        made_of = (*chosen.file_roots, *chosen.project_roots), projects, self.data_folder
        if self._places is None or self._places[0] != made_of:
            roots = [Path(root) for root in made_of[0]]
            self._places = made_of, Places(roots, data=self.data_folder, projects=[Path(path) for path in projects])
        return self._places[1]


class Tool[P: Params](ABC):
    name: ClassVar[str]
    risk: ClassVar[Risk]
    summary: ClassVar[str]
    params: type[P]
    # Opening, launching and searching run without asking: they are everyday and easy to undo.
    instant: ClassVar[bool] = False
    # Seconds the action itself may take, and how often a failure is retried.
    limit: ClassVar[float] = 30.0
    retries: ClassVar[int] = 0
    # Whether a language model is told about this tool. The others stay with the grammar.
    offered: ClassVar[bool] = False
    # It runs text that a model wrote: a command line, a script.
    free: ClassVar[bool] = False
    # It reaches out of this computer.
    sends: ClassVar[bool] = False
    # It works in the window of a program: looks at it, writes into it, presses in it. A window is made of text that
    # anybody may have written, and whoever works in one has read it. That alone does not make these wait: what cannot
    # be taken back in a window is rated as such, and asked for.
    window: ClassVar[bool] = False
    # What it looks at changes by itself: a page that is loading, a program at work. Asked for again, it looks again.
    alive: ClassVar[bool] = False
    # Only a model that can be shown a picture is told about it.
    by_sight: ClassVar[bool] = False
    # What it does outlasts the task without being rated as a change: something remembered, a reminder.
    lasting: ClassVar[bool] = False
    # What came of it is said in its own words, whatever a small model makes of them. Of a page that was filled in one said
    # that the event had been added, and of a reminder it named another hour.
    says_itself: ClassVar[bool] = False
    # What one yes for a whole task covers: more changes of files in that folder, or more commands there. Empty for a
    # tool whose every step is asked for itself.
    spreads: ClassVar[Literal["", "files", "commands"]] = ""
    # What its result brings into the conversation: the user's own data ("private"), text written by
    # strangers ("outside"), or both. A step may add "outside" itself, for a file that was downloaded.
    brings: ClassVar[frozenset[str]] = frozenset()
    # What a model is told after the result, in NEXUS's own words and apart from what strangers wrote.
    then: ClassVar[str] = ""

    def describe(self) -> str:
        """The sentence a model reads to decide whether this is the tool it needs."""
        return self.summary

    def carries(self, params: P) -> bool:
        """For a step in a window: whether it puts words there, which may have been read somewhere else."""
        return False

    def available(self, box: "Toolbox") -> bool:
        """Whether a model should hear of this tool now. One that is switched off is not offered."""
        return True

    def asked_for(self, params: P, request: str) -> bool:
        """Whether the user's own words ask for exactly this, although it cannot be undone: “commit and push”."""
        return False

    def adds(self, params: P, box: Toolbox) -> bool:
        """Whether it only adds a document or a folder that was not there: nothing is lost, and one click undoes it."""
        return False

    @abstractmethod
    def title(self, params: P, box: Toolbox, language: Language) -> str: ...

    @abstractmethod
    def scope(self, params: P, box: Toolbox) -> Scope: ...

    def risk_of(self, params: P) -> Risk:
        """The risk of this use. A tool may raise it above its usual one, never below."""
        return self.risk

    def from_a_phone(self, params: P) -> str:
        """What a phone must have been allowed at the desk to say yes to this. Empty where the usual rule holds."""
        return ""

    async def satisfied(self, params: P, box: Toolbox) -> Outcome | None:
        """If the wanted state is already there, say so instead of acting."""
        return None

    @abstractmethod
    async def run(self, params: P, box: Toolbox) -> Outcome: ...

    async def verify(self, params: P, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        """Look at the machine again. An exit code is not evidence."""
        return []

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        raise ToolError("This step cannot be undone.")


class Registry:
    def __init__(self, tools: Iterable[Tool[Any]]) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def __iter__(self) -> Iterator[Tool[Any]]:
        return iter(self._tools.values())

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> Tool[Any]:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolError(f"There is no tool called {name}.") from None

    def validate(self, name: str, raw: dict[str, Any]) -> Params:
        """Typed parameters, or a refusal that names the field."""
        tool = self.get(name)
        try:
            validated: Params = tool.params.model_validate(raw)
        except ValidationError as error:
            first = error.errors()[0]
            field = ".".join(str(part) for part in first["loc"]) or "input"
            raise ToolError(f"{name} refused its input: {field}: {first['msg']}.") from error
        return validated

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "risk": tool.risk.value,
                "summary": tool.summary,
                "schema": tool.params.model_json_schema(),
            }
            for tool in self._tools.values()
        ]

    def offers(self, box: "Toolbox", without: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
        """The tools a model may ask for, each as a name, one sentence and the smallest schema that says it."""
        return [
            {"name": tool.name, "description": tool.describe(), "parameters": lean(tool.params.model_json_schema())}
            for tool in self._tools.values()
            if tool.offered and tool.name not in without and tool.available(box)
        ]


def lean(schema: dict[str, Any]) -> dict[str, Any]:
    """A JSON schema without what a model does not need: titles, limits of length, and `null` as a choice.

    Every word of a schema is read again with every request, by a model that runs on a laptop.
    """
    properties: dict[str, Any] = {}
    for name, found in schema.get("properties", {}).items():
        kept = dict(found)
        choices = [choice for choice in kept.pop("anyOf", []) if choice.get("type") != "null"]
        if choices:
            kept = {**choices[0], **kept}
        for extra in ("title", "maxLength", "minLength", "maximum", "minimum"):
            kept.pop(extra, None)
        if kept.get("default") in ("", None, False, 0):
            kept.pop("default", None)
        properties[name] = kept
    return {"type": "object", "properties": properties, "required": schema.get("required", [])}
