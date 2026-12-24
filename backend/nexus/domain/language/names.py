"""Matching what was said to things that exist: projects, services, applications."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz

from nexus.domain.language.lexicon import FILLER, SERVICE_LABELS, SERVICES
from nexus.domain.language.text import find_phrase, keys
from nexus.domain.language.types import Kind, Target

# Too common to identify a project on their own: "app" must not select "Weather App".
_GENERIC = FILLER | frozenset(
    [
        "app",
        "web",
        "site",
        "api",
        "lab",
        "ai",
        "ia",
        "project",
        "projet",
        "main",
        "test",
        "demo",
        "new",
        "my",
        "data",
        "manager",
        "system",
        "platform",
    ]
)
_CLOSE_ENOUGH = 84.0
_SAME_SCORE = 4.0


@dataclass(frozen=True, slots=True)
class Named:
    kind: Kind
    id: str
    label: str
    names: tuple[tuple[str, ...], ...]

    @classmethod
    def of(cls, kind: Kind, id: str, label: str, aliases: Iterable[str] = ()) -> "Named":
        spoken = [keys(label), *(keys(alias) for alias in aliases)]
        # `DevBrain-AI`, `devbrain ai` and `devbrainai` are the same name said three ways.
        for name in list(spoken):
            parts = tuple(part for word in name for part in word.replace("_", "-").split("-") if part)
            spoken += [parts, ("".join(parts),)]
        return cls(kind, id, label, tuple(dict.fromkeys(name for name in spoken if name)))

    @property
    def target(self) -> Target:
        return Target(kind=self.kind, id=self.id, label=self.label)


@dataclass(frozen=True, slots=True)
class Match:
    named: Named
    score: float
    start: int
    end: int


class Names:
    """A set of names. Two entries that fit equally well are reported, never picked at random."""

    def __init__(self, entries: Iterable[Named]) -> None:
        self.entries = tuple(entries)

    def matches(self, said: Sequence[str]) -> list[Match]:
        """The best match, or every candidate that is as good as the best one."""
        found = [match for entry in self.entries if (match := self._score(entry, said))]
        if not found:
            return []
        found.sort(key=lambda match: (-match.score, -(match.end - match.start)))
        best = found[0]
        tied = [
            match
            for match in found
            if best.score - match.score < _SAME_SCORE and match.end - match.start == best.end - best.start
        ]
        # A longer name that contains the shorter one is the more precise reading.
        return tied if len(tied) > 1 else [best]

    def _score(self, entry: Named, said: Sequence[str]) -> Match | None:
        best: Match | None = None
        for name in entry.names:
            start = find_phrase(said, name)
            if start >= 0:
                # Exact names win over everything, the longest first.
                exact = Match(entry, 100.0 + 5.0 * len(name), start, start + len(name))
                best = exact if best is None or exact.score > best.score else best
        if best:
            return best
        for name in entry.names:
            joined = "".join(name)
            if len(joined) < 4:
                continue
            for size in {max(1, len(name) - 1), len(name), len(name) + 1}:
                for start in range(len(said) - size + 1):
                    window = said[start : start + size]
                    if window[0] in FILLER or window[-1] in FILLER:
                        continue
                    score = fuzz.ratio("".join(window), joined)
                    if score >= _CLOSE_ENOUGH and (best is None or score > best.score):
                        best = Match(entry, score, start, start + size)
            # "Sentinel" is enough for "Sentinel AI", unless another name shares the word.
            for word in name:
                if len(word) < 4 or word in _GENERIC:
                    continue
                for start, key in enumerate(said):
                    # "Sentinelle" is how the name is written when it was said in French.
                    score = 90.0 if key == word else 86.0 if len(word) >= 6 and fuzz.ratio(key, word) >= 88 else 0.0
                    if score and (best is None or best.score < score):
                        best = Match(entry, score, start, start + 1)
        return best


def service_names() -> Names:
    return Names(
        Named.of(Kind.SERVICE, service, SERVICE_LABELS[service], aliases) for service, aliases in SERVICES.items()
    )
