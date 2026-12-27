"""The state of the assistant as one machine. The interface draws this state and nothing else."""

from enum import StrEnum


class Phase(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"


_NEXT: dict[Phase, frozenset[Phase]] = {
    Phase.IDLE: frozenset({Phase.LISTENING, Phase.UNDERSTANDING}),
    Phase.LISTENING: frozenset({Phase.IDLE, Phase.UNDERSTANDING}),
    # A question or a greeting is answered without a plan.
    Phase.UNDERSTANDING: frozenset({Phase.PLANNING, Phase.COMPLETED, Phase.FAILED, Phase.IDLE}),
    # Cancelling is neither a success nor a failure, so every working phase can also rest.
    Phase.PLANNING: frozenset({Phase.AWAITING_APPROVAL, Phase.EXECUTING, Phase.COMPLETED, Phase.FAILED, Phase.IDLE}),
    Phase.AWAITING_APPROVAL: frozenset({Phase.EXECUTING, Phase.PLANNING, Phase.COMPLETED, Phase.FAILED, Phase.IDLE}),
    # Between two tools, a model reads what the first one found and thinks about the next.
    Phase.EXECUTING: frozenset(
        {Phase.VERIFYING, Phase.AWAITING_APPROVAL, Phase.PLANNING, Phase.COMPLETED, Phase.FAILED, Phase.IDLE}
    ),
    Phase.VERIFYING: frozenset(
        {Phase.EXECUTING, Phase.AWAITING_APPROVAL, Phase.PLANNING, Phase.COMPLETED, Phase.FAILED, Phase.IDLE}
    ),
    Phase.COMPLETED: frozenset({Phase.IDLE, Phase.LISTENING, Phase.UNDERSTANDING}),
    Phase.FAILED: frozenset({Phase.IDLE, Phase.LISTENING, Phase.UNDERSTANDING}),
}
RESTING = frozenset({Phase.IDLE, Phase.COMPLETED, Phase.FAILED})


class IllegalTransition(Exception):
    """A programming error: the assistant skipped a phase."""


class Lifecycle:
    def __init__(self) -> None:
        self.phase = Phase.IDLE

    def can(self, phase: Phase) -> bool:
        return phase in _NEXT[self.phase]

    def to(self, phase: Phase) -> bool:
        """Move to `phase`. Returns False if it is already there."""
        if phase is self.phase:
            return False
        if not self.can(phase):
            raise IllegalTransition(f"{self.phase} cannot be followed by {phase}")
        self.phase = phase
        return True


def transitions() -> dict[str, list[str]]:
    """The whole machine, for the documentation and its test."""
    return {phase.value: sorted(following.value for following in _NEXT[phase]) for phase in Phase}
