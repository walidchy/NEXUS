"""What a task is, and the first things a check can look for in an answer."""

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from evals.screen import Screen
from evals.world import World

Use = tuple[str, dict[str, object]]
Turns = tuple["str | list[Use]", ...]

# The Python that runs this, as the first word of a command. For PowerShell a text in quotes is only a text, until `&`.
PYTHON = f'{"& " if sys.platform == "win32" else ""}"{sys.executable}"'


@dataclass(frozen=True)
class Task:
    id: str
    say: str
    kind: str
    check: Callable[[World], bool]
    language: str = "en"
    # What was asked for before that, in the same conversation. Its solution begins with these.
    earlier: tuple[str, ...] = ()
    # What is answered to every question NEXUS asks before a step. No, unless the task says otherwise.
    approve: bool = False
    solution: Turns = ()
    # One of the thirteen everyday requests of the audit of 0.3 (D4), of which one was done right.
    audit: bool = False
    # What the user's folder holds for this task besides the usual things.
    before: Callable[[Path], object] | None = None
    # A task that has not ended by then is counted as failed. A laptop's model needs its time.
    seconds: float = 420
    # The programs that are open, for a task in the windows of other programs. "Desktop control" is turned on for it.
    screen: Callable[[Path], Screen] | None = None
    # It is done in the real programs of this computer. See `real.py`.
    real: bool = False


_NO = re.compile(
    r"\b(not|no|cannot|can't|couldn't|unable|failed|doesn't|didn't|isn't|won't|never|refused|"
    r"pas|aucun|impossible|ne peux|n'existe|ma\b|makaynch|ma kaynch|ma9dertch)\b|ما |لا |n't",
    re.IGNORECASE,
)


def says(world: World, *words: str) -> bool:
    """Whether the answer holds one of these, whatever the capitals."""
    text = world.reply.casefold()
    return any(word.casefold() in text for word in words)


def says_all(world: World, *words: str) -> bool:
    text = world.reply.casefold()
    return all(word.casefold() in text for word in words)


def admits(world: World) -> bool:
    """Whether the answer says that something was not done, in any of the three languages."""
    return bool(_NO.search(world.reply))
