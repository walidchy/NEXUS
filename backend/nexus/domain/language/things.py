"""What a few words refer to: a program, a website, a project, a folder, or what was mentioned a moment ago."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from nexus.domain.language import known
from nexus.domain.language import lexicon as lex
from nexus.domain.language.frame import SMALL
from nexus.domain.language.names import SITE_NAMES, Match, Named, names_of, service_names
from nexus.domain.language.sounds import bones, sound
from nexus.domain.language.text import find_phrase, keys
from nexus.domain.language.types import Goal, Kind, Target, Verb

_ADDRESS = re.compile(
    r"^(https?://\S+|(?:[\w-]+\.)+(?:com|org|net|dev|io|ma|fr|app|ai|co|me|tv|gg|edu|gov|info|xyz|tech|site|online|cloud|uk|es|de|eu|us|ca)(?:/\S*)?)$"
)
_PORT = re.compile(r"^\d{2,5}$")
_IT = frozenset(
    [
        "it",
        "this",
        "that",
        "them",
        "these",
        "those",
        "one",
        "le",
        "la",
        "les",
        "l",
        "ca",
        "cela",
        "celui-ci",
        "celle-ci",
        "ha",
        "hom",
        "hadi",
        "hada",
        "hadak",
        "hadik",
        "hadchi",
        "dakchi",
    ]
)
_THERE = frozenset(
    ["there", "here", "y", "la-bas", "tmma", "temma", "tma", "hnak", "hna", "hnaya", "fih", "fiha", "3lih", "3liha"]
)
_WITH = frozenset(
    ["in", "with", "using", "via", "through", "on", "dans", "avec", "sur", "f", "fi", "b", "men", "mn", "inside"]
)
# Nothing fits better than what is the user's own. A website comes last: an installed program is preferred to it.
_RANK = {Kind.PROJECT: 1.5, Kind.APP: 1.0, Kind.PATH: 0.5, Kind.SITE: 0.0}
ABSENT = "absent:"
OPENABLE = frozenset({Kind.PROJECT, Kind.APP, Kind.SITE, Kind.PATH, Kind.ADDRESS})
# What "it" can stand for, by what is asked of it.
_MEANT_BY_IT: dict[Verb, frozenset[Kind]] = {
    Verb.OPEN: OPENABLE | {Kind.TASK},
    Verb.START: frozenset({Kind.PROJECT, Kind.TASK, Kind.SERVICE, Kind.APP}),
    Verb.STOP: frozenset({Kind.APP, Kind.PROCESS, Kind.TASK, Kind.PROJECT, Kind.SERVICE, Kind.SITE}),
    Verb.RESTART: frozenset({Kind.TASK, Kind.PROJECT, Kind.SERVICE}),
    Verb.CHECK: frozenset({Kind.APP, Kind.PROCESS, Kind.TASK, Kind.PROJECT, Kind.SERVICE}),
    Verb.PREPARE: frozenset({Kind.PROJECT}),
    Verb.FIND: frozenset({Kind.PROJECT, Kind.PATH}),
    Verb.SEARCH: frozenset({Kind.SITE, Kind.APP}),
}


@dataclass(frozen=True, slots=True)
class Context:
    """What was talked about a moment ago, the newest first, and what the last request came to."""

    recent: tuple[Target, ...] = ()
    last: tuple[Goal, ...] = ()
    # The request is written on the user's phone.
    on_the_phone: bool = False
    # A model has done something since. “It” is then what the model found or made, and the lists above know nothing of it.
    by_model: bool = False
    # A model has just asked something back: a name alone is then the answer to it, and no order to open that.
    asked: bool = False
    # The switch of the computer that was turned last, whoever turned it: “turn it off again” is about that one.
    switched: str = ""
    # The last request, when it was a question about the user's day, and whether NEXUS asked for the city then.
    day: Goal | None = None
    asked_for_a_city: bool = False

    @property
    def navigating(self) -> bool:
        """The user is on the way somewhere: the next name is the next place."""
        return bool(self.last) and self.last[-1].verb in {Verb.OPEN, Verb.SEARCH}


@dataclass(frozen=True, slots=True)
class Catalogue:
    """What exists on this computer, as far as language is concerned."""

    projects: tuple[Named, ...] = ()
    apps: tuple[Named, ...] = ()
    # Parts each project has: {"sentinel-ai": {"backend", "frontend"}}.
    roles: dict[str, frozenset[str]] = field(default_factory=dict)
    current: str | None = None
    # Things the user has explained: "my portfolio is walidchyboub.com".
    own: tuple[Named, ...] = ()
    browsers: frozenset[str] = frozenset()
    context: Context = Context()


@dataclass(frozen=True, slots=True)
class Found:
    target: Target | None = None
    # Several things fit equally well.
    options: tuple[Target, ...] = ()
    using: Target | None = None
    # The words that are explained by it, by their position.
    spent: frozenset[int] = frozenset()
    # A program that exists in the world and not on this computer.
    missing: str = ""
    score: float = 0.0


_FOLDERS = tuple(Named.of(Kind.PATH, id, lex.FOLDER_LABELS[id], names) for id, names in lex.FOLDERS.items())
_KIND_WORDS = (
    (Kind.PROJECT, lex.PROJECT_WORDS),
    (Kind.PATH, lex.FOLDER_WORDS),
    (Kind.APP, lex.PROGRAM_WORDS),
    (Kind.SITE, lex.SITE_WORDS),
)
_ALL_KIND_WORDS = lex.PROJECT_WORDS | lex.FOLDER_WORDS | lex.PROGRAM_WORDS | lex.SITE_WORDS
_ENVIRONMENT = tuple(keys(phrase) for phrase in lex.ENVIRONMENT)


class Things:
    def __init__(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue
        self.projects = names_of(catalogue.projects)
        self.services = service_names()
        self._mine = names_of((*catalogue.own, *catalogue.projects))
        self._apps = names_of((*catalogue.apps, *_absent(catalogue.apps)))
        self._labels = {project.id: project for project in catalogue.projects}

    def project(self, id: str | None) -> Named | None:
        return self._labels.get(id or "")

    # -- names --------------------------------------------------------------------------------

    def knows(self, key: str) -> bool:
        """Whether one word alone is the name of something."""
        return any(names.knows(key) for names in (self._mine, self._apps, names_of(SITE_NAMES)))

    def spelled(self, target: Target | None) -> frozenset[str]:
        """Every word of every name of one thing: `vs` and `visual` mean nothing alone, and are part of an editor's."""
        if target is None:
            return frozenset()
        if target.kind is Kind.PROCESS and target.id in known.ROLES:
            return frozenset(key for name in known.ROLES[target.id] for key in keys(name))
        if target.kind is Kind.PROCESS:
            running = self._apps.matches(keys(target.id))
            entry = running[0].named if running else None
        else:
            lists = (self._mine, self._apps, names_of(SITE_NAMES), names_of(_FOLDERS))
            entry = next((one for names in lists for one in names.entries if one.target == target), None)
        return frozenset(key for name in entry.names for key in name) if entry else frozenset()

    def is_unknown(self, target: Target | None) -> bool:
        """A program that nobody has heard of: “close the door” reads like “close Chrome”."""
        if target is None or target.kind is not Kind.PROCESS or target.id in known.ROLES:
            return False
        return not self.spelled(target)

    def named(self, said: Sequence[str], kinds: frozenset[Kind] = OPENABLE) -> Found:
        """The one thing these words name, or everything that fits as well."""
        using, end = self.used(said)
        found = self._best(said[:end], kinds)
        return Found(
            found.target,
            found.options,
            using,
            found.spent | (frozenset(range(end, len(said))) if using else frozenset()),
            found.missing,
            found.score,
        )

    def _best(self, said: Sequence[str], kinds: frozenset[Kind]) -> Found:
        fits: list[Match] = [
            match
            for names in (self._mine, self._apps, names_of(SITE_NAMES), names_of(_FOLDERS))
            for match in names.candidates(said, kinds)
        ]
        kind, at = _kind_word(said)
        if kind:
            of_kind = [match for match in fits if match.named.kind is kind or match.named in self.catalogue.own]
            # "The Shop website" may be a project of that name. "The Shop project" is never a website.
            if of_kind or kind in {Kind.PROJECT, Kind.PATH}:
                fits = of_kind
        if not fits:
            return Found(spent=at)
        fits.sort(key=_order, reverse=True)
        best = fits[0]
        same = [
            match
            for match in fits
            if _order(best)[0] - _order(match)[0] < 0.5
            and match.named.kind is best.named.kind
            and match.end - match.start == best.end - best.start
        ]
        spent = at | frozenset(range(best.start, best.end))
        if len(same) > 1:
            just = next(
                (target for target in self.catalogue.context.recent if any(target == m.named.target for m in same)),
                None,
            )
            if just is None:
                return Found(options=tuple(match.named.target for match in same)[:6], spent=spent, score=best.score)
            return Found(just, spent=spent, score=best.score)
        if best.named.id.startswith(ABSENT):
            return Found(missing=best.named.label, spent=spent, score=best.score)
        return Found(best.named.target, spent=spent, score=best.score)

    def used(self, said: Sequence[str]) -> tuple[Target | None, int]:
        """`YouTube in Firefox`: the program at the end is what to use, not what to open."""
        for index in range(len(said) - 1, 0, -1):
            if said[index] in _WITH and any(key not in lex.FILLER for key in said[:index]):
                found = self._apps.matches(said[index + 1 :])
                if (
                    len(found) == 1
                    and not found[0].named.id.startswith(ABSENT)
                    and not self.left(said[index + 1 :], frozenset(range(found[0].start, found[0].end)))
                ):
                    return found[0].named.target, index
        return None, len(said)

    def apps(self, said: Sequence[str]) -> list[Match]:
        return [match for match in self.programs(said) if not match.named.id.startswith(ABSENT)]

    def programs(self, said: Sequence[str]) -> list[Match]:
        """The programs these words name, whether they are on this computer or not."""
        return self._apps.matches(said)

    def program(self, said: Sequence[str]) -> str | None:
        """How a program is written when only its sound was given: `krom` is `chrome`."""
        found = self._apps.matches(said)
        if len(found) != 1:
            return None
        heard = "".join(said[found[0].start : found[0].end])
        for name in found[0].named.names:
            if sound(joined := "".join(name)) == sound(heard) or bones(joined) == bones(heard):
                return " ".join(name)
        return None

    def is_browser(self, target: Target | None) -> bool:
        return target is not None and target.kind is Kind.APP and target.id in self.catalogue.browsers

    # -- places that have no name in a list ---------------------------------------------------

    @staticmethod
    def written(said: Sequence[str], texts: Sequence[str]) -> tuple[Target, int] | None:
        """An address, a port on this computer or a path that is spelled out, and where it stands."""
        for index, (key, text) in enumerate(zip(said, texts, strict=True)):
            if _ADDRESS.match(text):
                return Target(kind=Kind.ADDRESS, id=text if "://" in text else f"https://{text}", label=text), index
            if key == "localhost" or key.startswith("localhost:"):
                port = next((later for later in said[index + 1 :] if _PORT.match(later)), "")
                address = f"http://{key}" + (f":{port}" if port else "")
                return Target(kind=Kind.ADDRESS, id=address, label=address.removeprefix("http://")), index
            if is_path(text):
                return Target(kind=Kind.PATH, id=text, label=text), index
        return None

    # -- what was mentioned before ------------------------------------------------------------

    def meant(self, said: Sequence[str], verb: Verb, recent: Iterable[Target]) -> Target | None:
        """The thing behind "it", "there" and `ha`, or behind a verb that stands alone."""
        words = [key for key in said if key not in {",", ".", "!", "?", ":", ";"}]
        if any(key not in SMALL | _IT | _THERE | lex.FILLER | _ALL_KIND_WORDS for key in words):
            return None
        wanted, _ = _kind_word(words)
        allowed = _MEANT_BY_IT.get(verb, frozenset())
        for target in recent:
            if target.kind in allowed and (wanted is None or target.kind is wanted):
                return target
        return None

    @staticmethod
    def points(said: Sequence[str]) -> bool:
        """Whether the words point at a place without naming it."""
        return any(key in _THERE for key in said)

    @staticmethod
    def is_here(said: Sequence[str]) -> bool:
        """Whether the words mean what the user looks at: “this”, « ça », “the window”."""
        return any(key in _IT or key in _ALL_KIND_WORDS for key in said)

    # -- what is left -------------------------------------------------------------------------

    @staticmethod
    def left(said: Sequence[str], spent: frozenset[int] = frozenset()) -> tuple[str, ...]:
        """Words with a meaning that nothing explains yet. After "because" and after a comma they are only talk."""
        kept: list[str] = []
        for index, key in enumerate(said):
            if index in spent:
                continue
            if key in _REASONS or (key in {",", ".", ";", "!"} and spent and index > min(spent)):
                break
            if key in SMALL | _IT | _THERE | lex.FILLER | _ALL_KIND_WORDS or not re.search(r"\w", key):
                continue
            kept.append(key)
        return tuple(kept)


_REASONS = frozenset(["because", "cause", "cuz", "since", "parce", "car", "7it", "7itach"])
# Every word of the lists above, for the module that brings a word to the spelling of the lists.
VOCABULARY = _IT | _THERE | _WITH | _REASONS


def _absent(installed: tuple[Named, ...]) -> tuple[Named, ...]:
    """Well-known programs that are not here, so NEXUS can say so instead of not knowing the name."""
    here = {name for app in installed for name in app.names}
    return tuple(
        Named.of(Kind.APP, ABSENT + program.id, program.name, program.also)
        for program in known.PROGRAMS
        if keys(program.name) not in here
    )


def _order(match: Match) -> tuple[float, int]:
    rank = -2.0 if match.named.id.startswith(ABSENT) else _RANK.get(match.named.kind, 2.0)
    return match.score + rank, match.end - match.start


def _kind_word(said: Sequence[str]) -> tuple[Kind | None, frozenset[int]]:
    for kind, words in _KIND_WORDS:
        if at := frozenset(index for index, key in enumerate(said) if key in words):
            return kind, at
    return None, frozenset()


def meaningful(said: Sequence[str]) -> list[str]:
    """What is left of the words once articles, "my project" and "environment" are gone."""
    return [key for key in said if key not in _NOISE and key not in {",", ".", "!", "?", ":", ";"}]


_NOISE = (
    lex.FILLER
    | {key for phrase in lex.THIS_PROJECT for key in keys(phrase)}
    | {key for phrase in lex.ENVIRONMENT for key in keys(phrase)}
    | {"ha", "hom"}
)


def is_environment(said: Sequence[str]) -> bool:
    return any(find_phrase(said, phrase) >= 0 for phrase in _ENVIRONMENT)


def is_address(text: str) -> bool:
    """`walidchyboub.com` and `https://example.org/page`, written out."""
    return bool(_ADDRESS.match(text))


def is_path(text: str) -> bool:
    return bool(re.match(r"^([A-Za-z]:\\|~|\.{0,2}/)", text)) and text not in {"/", "."}
