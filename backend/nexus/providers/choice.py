"""Which model fits: on this computer from its memory, at a service from the list it gives.

Nobody has to know what "4B" means, or type the name of a model that will be called something else next month.
"""

import re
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


# -- services -------------------------------------------------------------------------------------


# The quick and cheap family of each service first: whoever speaks waits, and most requests are small ones.
_FAMILIES = {
    "claude": (r"claude-haiku-([\d-]+)", r"claude-sonnet-([\d-]+)", r"claude-\w+-([\d-]+)"),
    "openai": (r"gpt-([\d.]+)-luna", r"gpt-([\d.]+)-mini", r"gpt-([\d.]+)-terra", r"gpt-([\d.]+)"),
    "gemini": (r"gemini-([\d.]+)-flash", r"gemini-([\d.]+)-flash-lite", r"gemini-([\d.]+)-pro"),
}
# When a list cannot be had, because there is no line at the moment the key is saved.
USUAL = {"openai": "gpt-6-luna", "gemini": "gemini-3.8-flash"}
# What a list also holds: models for pictures and sound, for one trade only, and copies from one day.
_NOT_TO_TALK = re.compile(
    r"image|audio|realtime|transcri|tts|live|embed|moderation|search|instruct|codex|cyber|health|vision|robotics"
    r"|computer|veo|imagen|lyria|gemma|sora|dall|whisper|babbage|davinci|latest|preview|exp\b|\d{4}-\d{2}-\d{2}|-\d{8}$"
)


def sensible(provider: str, names: list[str]) -> list[str]:
    """The models of a service that NEXUS can work with, the one it would take first."""
    families = _FAMILIES.get(provider)
    if families is None:
        return sorted(names)
    ordered: list[str] = []
    for family in families:
        found = [(_version(match[1]), name) for name in names if (match := re.fullmatch(family, name))]
        ordered += [name for _, name in sorted(found, reverse=True) if name not in ordered]
    return [name for name in ordered if not _NOT_TO_TALK.search(name)]


def _version(written: str) -> tuple[int, ...]:
    """`5-5` and `5.5` are the same version, and the date behind some names is none."""
    return tuple(int(part) for part in re.split(r"[.-]", written) if part and len(part) < 5)
