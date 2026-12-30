"""Matching what was said to things that exist: projects, applications, websites, services."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz, process

from nexus.domain.language.known import SITES
from nexus.domain.language.lexicon import FILLER, SERVICE_LABELS, SERVICES
from nexus.domain.language.sounds import bones, sound
from nexus.domain.language.text import keys
from nexus.domain.language.types import Kind, Target

# Too common to identify something on their own: "app" must not select "Weather App".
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
        "tests",
        "demo",
        "new",
        "my",
        "data",
        "manager",
        "system",
        "platform",
        "desktop",
        "studio",
        "microsoft",
        "google",
        "adobe",
        "windows",
        "control",
        "panel",
        "tool",
        "tools",
        "player",
        "media",
        "launcher",
        "server",
        "client",
        "browser",
        "search",
        "music",
        "photos",
        "calendar",
        "docs",
        "sheets",
        "slides",
        "drive",
        "meet",
        "news",
        "hub",
        "store",
        "games",
        "visual",
        "command",
        "prompt",
        "text",
        "pro",
        "native",
        "cross",
        "community",
        "edition",
        "x64",
        "x86",
        "bit",
        "setup",
        "configuration",
        "about",
        "uninstall",
        "guide",
        "manual",
        "folder",
    ]
)
# How a thing stands, and never what it is called: “the program that is open” was heard as OpenAI.
_HOW_IT_STANDS = frozenset(
    ["open", "opened", "opens", "close", "closed", "running", "started", "ouvert", "ouverte", "me7loul", "m7loul"]
)
_CLOSE_ENOUGH = 84.0
_SAME_SCORE = 4.0
_EXACT, _ONE_WORD, _SAME_SOUND, _SAME_BONES = 100.0, 90.0, 87.0, 85.0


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

    @property
    def exact(self) -> bool:
        return self.score >= _EXACT


class Names:
    """A set of names. Two entries that fit equally well are reported, never picked at random."""

    def __init__(self, entries: Iterable[Named]) -> None:
        self.entries = tuple(entries)
        self._whole: dict[tuple[str, ...], list[Named]] = {}
        self._words: dict[str, list[Named]] = {}
        self._joined: dict[str, list[Named]] = {}
        self._sounds: dict[str, list[Named]] = {}
        self._bones: dict[str, list[Named]] = {}
        self._longest = 1
        for entry in self.entries:
            for name in entry.names:
                self._longest = max(self._longest, len(name))
                _add(self._whole, name, entry)
                joined = "".join(name)
                if len(joined) >= 4:
                    _add(self._joined, joined, entry)
                    if len(said := sound(joined)) >= 3:
                        _add(self._sounds, said, entry)
                    if len(kept := bones(joined)) >= 3:
                        _add(self._bones, kept, entry)
                for word in name:
                    if len(name) > 1 and len(word) >= 4 and word not in _GENERIC:
                        _add(self._words, word, entry)
        self._spelled, self._parts = tuple(self._joined), tuple(self._words)

    def has(self, said: Sequence[str]) -> bool:
        """Whether these words are a name as they stand, or the one word that tells a longer name: `docker`."""
        return tuple(said) in self._whole or (len(said) == 1 and said[0] in self._words)

    def knows(self, key: str) -> bool:
        """Whether this one word is a name, spelled as it is or as it sounds."""
        return (key,) in self._whole or (len(key) >= 4 and bones(key) in self._bones)

    def matches(self, said: Sequence[str], kinds: frozenset[Kind] | None = None) -> list[Match]:
        """The best match, or every candidate that is as good as the best one."""
        found = self.candidates(said, kinds)
        if not found:
            return []
        best = found[0]
        # A longer name that contains the shorter one is the more precise reading.
        return [
            match
            for match in found
            if best.score - match.score < _SAME_SCORE and match.end - match.start == best.end - best.start
        ]

    def candidates(self, said: Sequence[str], kinds: frozenset[Kind] | None = None) -> list[Match]:
        """Every entry that the words could mean, each at its best place, the most likely first."""
        found: dict[tuple[Kind, str], Match] = {}

        def add(entries: Iterable[Named], score: float, start: int, end: int) -> None:
            for entry in entries:
                if kinds is not None and entry.kind not in kinds:
                    continue
                key = (entry.kind, entry.id)
                known = found.get(key)
                if known is None or (score, end - start) > (known.score, known.end - known.start):
                    found[key] = Match(entry, score, start, end)

        for start in range(len(said)):
            for size in range(1, min(self._longest + 1, len(said) - start) + 1):
                window = tuple(said[start : start + size])
                if entries := self._whole.get(window):
                    # Exact names win over everything, the longest first.
                    add(entries, _EXACT + 5.0 * size, start, start + size)
                if window[0] in FILLER or window[-1] in FILLER or size > 4 or {*window} <= _HOW_IT_STANDS:
                    continue
                joined = "".join(window)
                if len(joined) < 4:
                    continue
                add(self._sounds.get(sound(joined), ()), _SAME_SOUND, start, start + size)
                if len(kept := bones(joined)) >= 3 and _alike(joined, kept):
                    add(self._bones.get(kept, ()), _SAME_BONES, start, start + size)
                for spelled, score, _ in process.extract(
                    joined, self._spelled, scorer=fuzz.ratio, score_cutoff=_CLOSE_ENOUGH, limit=4
                ):
                    add(self._joined[spelled], min(score, 99.0), start, start + size)
            self._one_word(said[start], start, add)
        return sorted(found.values(), key=lambda match: (-match.score, -(match.end - match.start)))

    def _one_word(self, key: str, start: int, add: "_Add") -> None:
        """`Sentinel` is enough for `Sentinel AI`. `Sentinelle` is how it is written when it is said in French."""
        if entries := self._words.get(key):
            add(entries, _ONE_WORD, start, start + 1)
        elif len(key) >= 5 and key not in FILLER:
            for word, _, _ in process.extract(key, self._parts, scorer=fuzz.ratio, score_cutoff=88, limit=3):
                if len(word) >= 6:
                    add(self._words[word], _ONE_WORD - _SAME_SCORE, start, start + 1)


_Add = Callable[[Iterable[Named], float, int, int], None]


def _alike(word: str, kept: str) -> bool:
    """Three consonants are little to go by: then the word must have no others, as `yotob` for YouTube."""
    return len(kept) >= 4 or len(word) <= 7


def _add[Key](table: dict[Key, list[Named]], key: Key, entry: Named) -> None:
    entries = table.setdefault(key, [])
    if entry not in entries:
        entries.append(entry)


@lru_cache(maxsize=16)
def names_of(entries: tuple[Named, ...]) -> Names:
    """The same list is looked through many times, and preparing it costs more than looking."""
    return Names(entries)


def service_names() -> Names:
    return _SERVICES


_SERVICES = Names(
    Named.of(Kind.SERVICE, service, SERVICE_LABELS[service], aliases) for service, aliases in SERVICES.items()
)
SITE_NAMES = tuple(Named.of(Kind.SITE, site.id, site.name, site.also) for site in SITES)
