"""A plan is a graph of typed steps. It is complete before anything runs."""

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from nexus.domain.language.text import plain
from nexus.domain.language.types import Language, Unclear

# Words a person reads before saying yes, or afterwards to know what was done. The name of a file or of a
# window comes from outside, and may hold characters that show it in another order than it is written in.
Shown = Annotated[str, AfterValidator(plain)]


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
    label: Shown
    detail: Shown = ""
    took_ms: float = 0.0


# How much NEXUS does without asking first: one switch, chosen on the first day and kept in the settings.
#   full  everything runs, and one yes is asked for what cannot be undone or lies outside the user's folders
#   ask   every change is shown and waits for a yes
#   read  NEXUS looks and answers, and changes nothing
# The places and commands that are never touched stay closed in all three.
Trust = Literal["full", "ask", "read"]


class Origin(BaseModel):
    """Where a request came from. It limits which permissions count."""

    model_config = ConfigDict(frozen=True)

    channel: Literal["typed", "voice", "automation", "phone"] = "typed"
    by: Literal["grammar", "model"] = "grammar"
    automation: str | None = None
    # The phone it was written on. What it may say yes to is chosen for each of them.
    phone: str = ""
    # It was spoken. The answer is a few words that are read aloud, and a yes that was only said allows less.
    aloud: bool = False


class Step(BaseModel):
    # A step is filled in while it runs, and what is written into it then is checked like the rest.
    model_config = ConfigDict(validate_assignment=True)

    id: str
    tool: str
    params: dict[str, Any]
    title: Shown
    needs: list[str] = Field(default_factory=list)
    risk: Risk
    scope: str
    scope_label: Shown
    fingerprint: str
    decision: Literal["allow", "ask", "deny"] = "ask"
    reason: Shown = ""
    rememberable: bool = False
    # It is shown because of what this task has read before it, and not only because of what it does.
    careful: bool = False
    # What a yes for the whole task would cover beside this step: “files” or “commands”, and the folder they stay in.
    spreads: Literal["", "files", "commands"] = ""
    within: Shown = ""
    # The user said yes before the step's turn came.
    allowed: bool = False
    state: StepState = StepState.PENDING
    attempts: int = 0
    summary: Shown = ""
    error: Shown | None = None
    hint: Shown | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    # What the step found, in full, for the model that asked for it: the text of a file, the output of a
    # command. It lives as long as the task and is neither stored nor shown.
    told: str = Field(default="", exclude=True, repr=False)
    # What such a model is shown beside it: its kind and its data, in base 64. It is let go as soon as it was handed on.
    picture: dict[str, str] | None = Field(default=None, exclude=True, repr=False)
    undoable: bool = False
    started_at: str | None = None
    finished_at: str | None = None


class Plan(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    id: str
    conversation: str
    request: Shown
    language: Language
    origin: Origin
    state: PlanState = PlanState.PLANNED
    steps: list[Step] = Field(default_factory=list)
    unclear: list[Unclear] = Field(default_factory=list)
    reply: Shown = ""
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
