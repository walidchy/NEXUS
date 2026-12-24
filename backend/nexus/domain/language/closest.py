"""The nearest order to a sentence that was heard badly: "des Mardoker" → "démarre Docker".

The result is only ever a question back to the user. NEXUS does not act on a guess.
"""

import re
from collections.abc import Iterable, Iterator

from rapidfuzz import fuzz

from nexus.domain.language.names import Named
from nexus.domain.language.text import fold

_CLOSE_ENOUGH = 78.0
_CLEARLY_BETTER = 3.0
_PROJECT = {
    "en": (
        "prepare {}",
        "open {}",
        "stop {}",
        "run the tests of {}",
        "start the backend of {}",
        "stop the backend of {}",
    ),
    "fr": (
        "prépare {}",
        "ouvre {}",
        "arrête {}",
        "lance les tests de {}",
        "démarre le backend de {}",
        "arrête le backend de {}",
    ),
}
_SERVICE = {
    "en": ("start {}", "stop {}", "restart {}", "check {}"),
    "fr": ("démarre {}", "arrête {}", "redémarre {}", "vérifie que {} répond"),
}
_APP = {"en": ("open {}", "close {}"), "fr": ("ouvre {}", "ferme {}")}
_FIXED = {
    "en": ("cancel", "undo", "why is my computer slow", "how much memory is free", "what can you do"),
    "fr": (
        *("annule", "annule la dernière action", "pourquoi mon ordinateur est lent"),
        *("combien de mémoire reste-t-il", "que peux-tu faire"),
    ),
}
# Letters that sound alike in both languages, the longest first.
_SOUNDS = tuple(
    (re.compile(pattern), sound)
    for pattern, sound in (
        *((r"10", "dis"), (r"x$", "s"), (r"eaux?|aux?", "o"), (r"ph", "f"), (r"qu|q", "k"), (r"chr", "kr")),
        *((r"ck", "k"), (r"sch|ch|sh", "x"), (r"ou|oo", "u")),
        *((r"c(?=[eiy])", "s"), (r"c", "k"), (r"th", "t"), (r"h", ""), (r"y", "i"), (r"z", "s"), (r"ai|ei", "e")),
        *((r"g(?=[ei])", "j"), (r"ent$|er$|ez$|es$|e$", ""), (r"[an]m(?=[bp])", "an"), (r"(.)\1+", r"\1")),
    )
)


def sound(text: str) -> str:
    """One rough spelling for words that are pronounced alike."""
    joined = []
    for word in re.findall(r"[a-z0-9]+", fold(text).replace("postgresql", "postgres")):
        for pattern, replacement in _SOUNDS:
            word = pattern.sub(replacement, word)
        joined.append(word)
    return re.sub(r"(.)\1+", r"\1", "".join(joined))


# Nobody says the maker's name aloud.
_MAKER = re.compile(r"(?i)^(?:google|microsoft|mozilla|adobe|jetbrains)\s+(?=\w)")


def _orders(projects: Iterable[Named], services: Iterable[Named], apps: Iterable[Named]) -> Iterator[str]:
    for language, fixed in _FIXED.items():
        yield from fixed
        for names, patterns in ((projects, _PROJECT), (services, _SERVICE), (apps, _APP)):
            for name in names:
                for pattern in patterns[language]:
                    yield pattern.format(_MAKER.sub("", name.label))


def closest(heard: str, projects: Iterable[Named], services: Iterable[Named], apps: Iterable[Named]) -> str | None:
    """The order that sounds like this one, if exactly one does."""
    said = sound(heard)
    if len(said) < 4:
        return None
    scored = sorted(
        ((fuzz.ratio(said, sound(order)), order) for order in _orders(projects, services, apps)), reverse=True
    )
    best, order = scored[0]
    second = next((score for score, other in scored if other != order), 0.0)
    return order if best >= _CLOSE_ENOUGH and best - second >= _CLEARLY_BETTER else None
