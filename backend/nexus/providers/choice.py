"""Which built-in model fits this computer, decided from its memory. Nobody has to know what "4B" means."""

from typing import NamedTuple


class Fit(NamedTuple):
    pack: str
    # Tokens the model may hold at once: the instructions, the tools, the conversation and what tools found.
    context: int
    why: str


def suited(memory_gb: float) -> Fit:
    """The quick model, with as much room as the computer has.

    It used to be the largest one that fits. On NEXUS's own tasks the larger Gemma did no better and took twice as
    long, and whoever has spoken waits. It is in the list for those who want it.
    """
    room = 16384 if memory_gb >= 15 else 12288 if memory_gb >= 7.5 else 8192
    return Fit(
        "mind-quick",
        room,
        f"{memory_gb:.0f} GB of memory: the quick model, which did best at NEXUS's own tasks for its speed",
    )


def idle_for(memory_gb: float) -> float:
    """Seconds a built-in model stays in memory after its last answer. It comes back in a few seconds, so a small
    computer gets its memory back early."""
    return 600.0 if memory_gb < 11 else 3600.0 if memory_gb < 23 else 4 * 3600.0


def context_for(pack: str, memory_gb: float) -> int:
    """How much a chosen model may hold on this computer. A small model on a large computer gains nothing."""
    return 8192 if pack in {"mind-small", "mind-medium"} else suited(memory_gb).context
