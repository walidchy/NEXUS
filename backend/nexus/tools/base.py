"""One tool is one command: typed input, a stated scope, an action and a way to check it.

A language model never runs anything by itself. It asks for a tool by name, with arguments, and the
request then takes the same road as a sentence from the user: the arguments are validated, the policy
decides, the runner acts and looks again, and the audit trail keeps it.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.security.policy import Scope

if TYPE_CHECKING:
    from nexus.application.bus import Bus
    from nexus.application.knowledge import Knowledge
    from nexus.application.memory import MemoryService
    from nexus.application.monitor import Monitor
    from nexus.application.reminders import Reminders
    from nexus.infrastructure.database.repositories import Projects
    from nexus.infrastructure.hands import Hands
    from nexus.infrastructure.hosts import Application, Host
    from nexus.infrastructure.supervisor import Supervisor
    from nexus.infrastructure.vision import Vision
    from nexus.infrastructure.web import Web
    from nexus.providers import Mind
    from nexus.security import Places
    from nexus.settings import SettingsStore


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

    @property
    def places(self) -> "Places":
        from pathlib import Path

        from nexus.security import Places

        chosen = self.settings.current
        roots = [Path(root) for root in (*chosen.file_roots, *chosen.project_roots)]
        roots += [Path(project.path) for project in self.projects.all()]
        return Places(roots, data=self.data_folder)

    data_folder: Any = None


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
    # What it does outlasts the task without being rated as a change: something remembered, a reminder.
    lasting: ClassVar[bool] = False
    # What its result brings into the conversation: the user's own data ("private"), text written by
    # strangers ("outside"), or both. A step may add "outside" itself, for a file that was downloaded.
    brings: ClassVar[frozenset[str]] = frozenset()
    # What a model is told after the result, in NEXUS's own words and apart from what strangers wrote.
    then: ClassVar[str] = ""

    def describe(self) -> str:
        """The sentence a model reads to decide whether this is the tool it needs."""
        return self.summary

    def available(self, box: "Toolbox") -> bool:
        """Whether a model should hear of this tool now. One that is switched off is not offered."""
        return True

    @abstractmethod
    def title(self, params: P, box: Toolbox, language: Language) -> str: ...

    @abstractmethod
    def scope(self, params: P, box: Toolbox) -> Scope: ...

    def risk_of(self, params: P) -> Risk:
        """The risk of this use. A tool may raise it above its usual one, never below."""
        return self.risk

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
