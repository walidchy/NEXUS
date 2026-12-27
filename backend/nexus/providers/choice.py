"""Which built-in model fits this computer, decided from its memory. Nobody has to know what "4B" means."""

from typing import NamedTuple


class Fit(NamedTuple):
    pack: str
    # Tokens the model may hold at once: the instructions, the tools, the conversation and what tools found.
    context: int
    why: str


def suited(memory_gb: float) -> Fit:
    """The largest model that leaves the computer room to breathe."""
    if memory_gb >= 23:
        return Fit("mind-deep", 16384, f"{memory_gb:.0f} GB of memory: enough for the most able model")
    if memory_gb >= 15:
        return Fit("mind-large", 16384, f"{memory_gb:.0f} GB of memory: the model NEXUS is made for, with room to read")
    if memory_gb >= 7.5:
        return Fit("mind-large", 12288, f"{memory_gb:.0f} GB of memory: the model NEXUS is made for")
    return Fit("mind-medium", 8192, f"{memory_gb:.0f} GB of memory: a smaller model, for simple tasks")


def context_for(pack: str, memory_gb: float) -> int:
    """How much a chosen model may hold on this computer. A small model on a large computer gains nothing."""
    fit = suited(memory_gb)
    return fit.context if pack in {"mind-large", "mind-deep"} else 8192
