"""A plan is a graph of typed steps. It is complete before anything runs."""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from nexus.domain.language.types import Language, Unclear


class Risk(StrEnum):
    READ_ONLY = "read_only"  # looks at something
    LOW = "low"  # opens or starts what the user already has
    SENSITIVE = "sensitive"  # changes files, stops something or acts inside another application
    DESTRUCTIVE = "destructive"  # may lose work, and cannot be undone
    PROHIBITED = "prohibited"  # never runs, whoever asks


class StepState(StrEnum):
    PENDING = "pending"
    WAITING = "waiting"
    RUNNING = "running"
    VERIFYING = "verifying"
    DONE = "done"
    ALREADY = "already"
    FAILED = "failed"
    REFUSED = "refused"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    UNDONE = "undone"


FINISHED = frozenset(StepState) - {
    StepState.PENDING,
    StepState.WAITING,
    StepState.RUNNING,
    StepState.VERIFYING,
}
SATISFIED = frozenset({StepState.DONE, StepState.ALREADY})


class PlanState(StrEnum):
    PLANNED = "planned"
    WAITING = "waiting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class Evidence(BaseModel):
    """What was observed after a step, in words the user can check."""

    ok: bool
    label: str
    detail: str = ""
    took_ms: float = 0.0


# How much NEXUS does without asking first. The user chooses it once, on the first day or in the settings.
#   ask      every new change is shown and waits for a yes
#   trusted  what the user asks for is done; only what cannot be undone is asked, and a spoken yes is enough
#   full     what the user asks for is done, whatever it is
Trust = Literal["ask", "trusted", "full"]


class Origin(BaseModel):
    """Where a request came from. It limits which permissions count."""

    model_config = ConfigDict(frozen=True)

    channel: Literal["typed", "voice", "automation"] = "typed"
    by: Literal["grammar", "model"] = "grammar"
    automation: str | None = None
    # False for a sentence heard in an open conversation that did not name NEXUS: it may not have been an order.
    addressed: bool = True


class Step(BaseModel):
    id: str
    tool: str
    params: dict[str, Any]
    title: str
    needs: list[str] = Field(default_factory=list)
    risk: Risk
    scope: str
    scope_label: str
    fingerprint: str
    decision: Literal["allow", "ask", "deny"] = "ask"
    reason: str = ""
    rememberable: bool = False
    # The user said yes before the step's turn came.
    allowed: bool = False
    state: StepState = StepState.PENDING
    attempts: int = 0
    summary: str = ""
    error: str | None = None
    hint: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    undoable: bool = False
    started_at: str | None = None
    finished_at: str | None = None


class Plan(BaseModel):
    id: str
    conversation: str
    request: str
    language: Language
    origin: Origin
    state: PlanState = PlanState.PLANNED
    steps: list[Step] = Field(default_factory=list)
    unclear: list[Unclear] = Field(default_factory=list)
    reply: str = ""
    created_at: str
    finished_at: str | None = None

    def step(self, id: str) -> Step:
        return next(step for step in self.steps if step.id == id)

    @property
    def waiting(self) -> list[Step]:
        return [step for step in self.steps if step.state is StepState.WAITING]


def order(steps: list[Step]) -> list[Step]:
    """Steps after everything they need. Raises when the graph has a loop or a missing step."""
    known = {step.id: step for step in steps}
    done: list[Step] = []
    seen: dict[str, bool] = {}

    def visit(step: Step, trail: tuple[str, ...]) -> None:
        if seen.get(step.id):
            return
        if step.id in trail:
            raise ValueError("These steps wait for each other: " + " → ".join((*trail, step.id)))
        for need in step.needs:
            if need not in known:
                raise ValueError(f"Step {step.id} needs {need}, which does not exist")
            visit(known[need], (*trail, step.id))
        seen[step.id] = True
        done.append(step)

    for step in steps:
        visit(step, ())
    return done
