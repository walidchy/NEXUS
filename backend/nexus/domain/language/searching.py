"""“Type lofi in the search bar”: whoever says that wants to see what is found, and not letters in a field.

Only a page of results is left of it: the field, the click into it and the Enter key are the way there. The words are kept
as they were said, and beside them the site whose search was named, if one was.
"""

from collections.abc import Callable, Sequence
from typing import NamedTuple

from nexus.domain.language.sounds import bones
from nexus.domain.language.text import Word
from nexus.domain.language.types import Target


class Typed(NamedTuple):
    words: Sequence[Word]
    site: Target | None
    # How many words the order takes, the Enter key included.
    size: int


# How many of these words name a website, from the first one on, and which one.
SiteAt = Callable[[Sequence[Word]], tuple[Target, int] | None]


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


_TYPE = _set(
    "type write enter put input insert tape taper tapes tapez ecris ecrire ecrivez saisis saisir saisissez entre mets mettre"
)
_TYPE_IN_DARIJA = frozenset(bones(word) for word in ("kteb", "tapi", "7ot", "dir", "dekhel", "dkhel"))
_TYPES_ONLY = _set("type tape taper tapes tapez saisis saisir saisissez")
_WRITES = _set("write ecris ecrire ecrivez")
_TYPES_IN_DARIJA = frozenset(bones(word) for word in ("kteb", "tapi"))
_SOMETHING = _set("a an un une des chi some to that")
_FOR_ME = _set("me moi liya lia lya li for pour")
_INTO = _set("in into inside on at to dans sur a au en f fi b 3la")
_SMALL = _set("the this that my a an la le l les ta ton cette ce de d du of had dyal dial")
_BAR = _set("bar box field barre champ zone case input bara khana lbar lbarre")
_SEARCH = _set(
    "search recherche recherches searchbar research lsearch lrecherche l-recherche l-search b7et lb7et l-b7et serch sirch"
    " lserch lsirch lsearch-bar"
)
_OF = _set("of on in for from de du d sur dans dyal dial f fi b 3la")
_THEN = _set("and then et puis w o ou")
_SENDS = _set(
    "press hit click tap enter return go search ok entree entrer valide validez appuie clique sur brek werrek 3la recherche"
    " it lance cherche serchi chercher the la le button bouton key touche please stp 3afak now maintenant daba"
)


def typed(words: Sequence[Word], site_at: SiteAt, verb: bool = True) -> Typed | None:
    """What is to be typed into a search field, or nothing when the sentence is about something else.

    `verb` is whether the sentence has to begin with a verb of typing. After “search for” it has been read already.
    """
    said = [word.key for word in words]
    start = 0
    if verb and said and said[0] in _INTO and (field := _field(words, 1, site_at)):
        # “In the search bar, type lofi”
        start = _after_the_verb(said, _after_a_break(words, field[0]))
        return Typed(words[start:], field[1], len(said)) if start else None
    if verb:
        start = _after_the_verb(said, 0)
        if not start:
            return None
    for at in range(start, len(said) - 1):
        if said[at] not in _INTO or not (field := _field(words, at + 1, site_at)):
            continue
        end, site = field
        if at > start:
            size = end + _sent(said[end:])
            return Typed(words[start:at], site, size) if size == len(said) or _goes_on(words[size]) else None
        return Typed(words[_after_a_break(words, end) :], site, len(said))
    return None


def _after_the_verb(said: Sequence[str], at: int) -> int:
    """Behind “type” and “for me”, or nothing when no verb of typing stands there."""
    if at >= len(said) or not (said[at] in _TYPE or bones(said[at]) in _TYPE_IN_DARIJA):
        return 0
    at += 1
    while at < len(said) and said[at] in _FOR_ME:
        at += 1
    return at


def _after_a_break(words: Sequence[Word], at: int) -> int:
    while at < len(words) and (words[at].is_break or words[at].key == ":"):
        at += 1
    return at


def typed_there(words: Sequence[Word]) -> Sequence[Word]:
    """“Open YouTube and type Mr Beast”: what is typed right after such a site was opened is what is looked for on it. Nobody
    writes “a letter” there, though."""
    said = [word.key for word in words]
    if not said or not (said[0] in _TYPES_ONLY | _WRITES or bones(said[0]) in _TYPES_IN_DARIJA):
        return ()
    start = 1
    while start < len(said) and said[start] in _FOR_ME:
        start += 1
    return () if start < len(said) and said[start] in _SOMETHING else words[start:]


def _field(words: Sequence[Word], at: int, site_at: SiteAt) -> tuple[int, Target | None] | None:
    """Where the name of a search field ends that begins at `at`, and the site it belongs to: “the search bar”, “the YouTube
    search”, « la barre de recherche de Google », `recherche dyal youtube`."""
    said, site = [word.key for word in words], None
    while at < len(said) and said[at] in _SMALL | _BAR:
        at += 1
    begins = at
    if at < len(said) and said[at] not in _SEARCH and (named := site_at(words[at:])):
        site, at = named[0], at + named[1]
        while at < len(said) and said[at] in _SMALL | _BAR:
            at += 1
    if at < len(said) and said[at] in _SEARCH:
        at += 1
    elif not _SEARCH & set(said[begins:at]):  # “Google Search” is a name of Google
        return None
    while at < len(said) and said[at] in _BAR:
        at += 1
    behind = at
    while behind < len(said) and said[behind] in _OF | _SMALL:
        behind += 1
    if site is None and (named := site_at(words[behind:])):
        site, at = named[0], behind + named[1]
    return at, site


def _sent(rest: Sequence[str]) -> int:
    """How many words “…and press Enter” takes, which is what a search does anyway."""
    size = 0
    for at, key in enumerate(rest):
        if key in _SENDS or not any(sign.isalnum() for sign in key):
            size = at + 1
        elif key not in _THEN:
            break
    return size


def _goes_on(word: Word) -> bool:
    return word.is_break or word.key in _THEN
