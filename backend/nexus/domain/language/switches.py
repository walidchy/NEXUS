"""The switches of the computer itself, by the names people give them: “dark mode”, « coupe le wifi », `tfi bluetooth`.

A model finds them too, in three to ten seconds, and to “turn it off again” one said that it was off and had touched nothing.
Each of these is a few words and nothing else. Whatever says more is left to a model.
"""

from collections.abc import Sequence
from typing import NamedTuple

from nexus.domain.language.frame import SMALL
from nexus.domain.language.text import keys


class Switch(NamedTuple):
    action: str
    # How bright, from 0 to 100, or how much more or less: `+20`.
    value: str = ""


# What brings back what was there before.
OPPOSITE = {
    "dark mode": "light mode",
    "light mode": "dark mode",
    "wifi on": "wifi off",
    "wifi off": "wifi on",
    "bluetooth on": "bluetooth off",
    "bluetooth off": "bluetooth on",
}
_STEP = 20


def _phrases(ways: str) -> list[tuple[str, ...]]:
    return sorted((keys(way) for way in ways.split("|")), key=len, reverse=True)


def _set(words: str) -> frozenset[str]:
    return frozenset(keys(words))


_THINGS = {
    "dark": _phrases(
        "dark mode|dark theme|dark mod|night mode|black mode|black theme|mode sombre|theme sombre|mode noir|theme noir|mode nuit"
        "|mode dark|wd3 dakn|lwd3 dakn|wd3 lili"
    ),
    "light": _phrases(
        "light mode|light theme|light mod|bright mode|white mode|mode clair|theme clair|mode blanc|mode jour|mode light"
    ),
    "wifi": _phrases("wifi|wi-fi|wi fi|lwifi|l-wifi|wireless"),
    "bluetooth": _phrases("bluetooth|blutooth|blue tooth|bluetouth|lbluetooth|l-bluetooth|blotot|lblotot"),
    "screenshot": _phrases(
        "screenshot|screen shot|skrin shut|skrinshut|capture d ecran|capture de l ecran|capture ecran|capture|photo de l ecran"
        "|photo d ecran|picture of my screen|picture of the screen|tswira dyal ecran|tswira d ecran|tswira d l ecran"
    ),
    "bin": _phrases("recycle bin|recycling bin|trash can|trash bin|trash|bin|corbeille|lakorbi|lacorbeille|poubelle"),
    "brightness": _phrases(
        "screen brightness|brightness|luminosite de l ecran|luminosite|dow dyal l ecran|dow dyal ecran|dow d l ecran|dow d ecran"
        "|dow"
    ),
}
_ON = _set(
    "on enable activate turn switch set use go start put active activer activez mets met mettre allume passe ch3el khdem chghel dir 7ell activi rej3 reje3"
)
_OFF = _set(
    "off disable deactivate stop kill cut desactive desactiver coupe couper eteins enleve arrete tfi 7bes sedd 7iyed 7yed 7eyed desactivi coupi"
)
_TAKES = _set("take make capture get do prends prendre fais faire khoud dir sewwer sawb jib")
_EMPTIES = _set("empty clear clean vide vider nettoie khwi khewwi khoya n99i ne99i")
_UP = _set("up increase raise brighter more higher plus augmente augmenter monte zid zidli tle3 kter")
_DOWN = _set(
    "down decrease reduce lower less dimmer darker dim moins baisse baisser diminue reduis n9es ne99es hbet 9el"
)
_BRIGHTER, _DIMMER = _set("brighter lumineux lumineuse claire"), _set("dimmer darker sombre")
# “A bit more”, « encore », `zid chwiya`: only after a change of the brightness.
_ONCE_MORE, _LITTLE = _set("again encore more plus zid"), _set("bit little peu chwiya slightly")
_NEVER = _set("not no don dont never ne pas jamais ma mach bla sans without matfich")
_SCREEN = _set("screen ecran display")
_AROUND = SMALL | _set(
    "mode in to at by my the a bit little lot percent % again back please en un peu au a f fi d l de du la le chwiya 3afak dyali computer pc windows"
)
# “Turn it off again”, « rallume-le », `3awed ch3lo`.
_IT = _set("it that le la ha them this ca")
_TURNS = _set(
    "turn switch put set make eteins desactive coupe enleve rallume allume active reactive remets tfi 7bes sedd ch3el khdem chghel 3awed off on again back encore tani"
)


def switch_in(said: Sequence[str], last: str = "") -> Switch | None:
    """The switch that these words are about, if they say nothing else. `last` is the one that was turned just now."""
    # « Rallume-le » is two words, and “Wi-Fi” is one.
    whole = (word.replace("wi-fi", "wifi").replace("l-", "l") for word in said if word not in {",", ".", "!", "?"})
    words = [part for word in whole for part in word.split("-") if part]
    if not 0 < len(words) <= 12 or {*words} & _NEVER:
        return None
    if last in OPPOSITE and {*words} & _IT and {*words} <= _IT | _TURNS | SMALL:
        return _again(words, last)
    if last == "brightness" and _is_all(words, _IT | _UP | _DOWN | _ONCE_MORE | _LITTLE | _TURNS | _ON | _SCREEN):
        return _more_of_it({*words})
    for thing, ways in _THINGS.items():
        for way in ways:
            at = next((at for at in range(len(words)) if tuple(words[at : at + len(way)]) == way), -1)
            if at >= 0:
                return _turned(thing, words[:at] + words[at + len(way) :])
    # “Make the screen brighter”.
    if (
        {*words} & _SCREEN
        and (more := {*words} & (_BRIGHTER | _DIMMER))
        and _is_all(words, _SCREEN | more | _ON | _TAKES)
    ):
        return Switch("brightness", f"{'+' if more & _BRIGHTER else '-'}{_STEP}")
    return None


def _more_of_it(words: set[str]) -> Switch | None:
    """“A bit more”, “not so bright, lower”: the brightness was changed just now, and goes on from there."""
    up, down = bool(words & (_UP | _BRIGHTER)), bool(words & (_DOWN | _DIMMER))
    if up == down:
        return None
    return Switch("brightness", f"{'+' if up else '-'}{_STEP // 2 if words & _LITTLE else _STEP}")


def _again(words: list[str], last: str) -> Switch | None:
    off, on = bool({*words} & _OFF), bool({*words} & (_ON - {"turn", "switch", "put", "set"} | {"rallume", "reactive"}))
    if off == on:
        return None
    # “It” is what was asked for last. With dark mode on, “turn it off” is light mode, and so is “turn it off” said twice.
    named = last if last in {"dark mode", "wifi on", "bluetooth on"} else OPPOSITE[last]
    return Switch(OPPOSITE[named] if off else named)


def _turned(thing: str, left: list[str]) -> Switch | None:
    said = {*left}
    off = bool(said & _OFF)
    match thing:
        case "dark" | "light" if _is_all(left, _ON | _OFF):
            return Switch("dark mode" if (thing == "dark") != off else "light mode")
        case "wifi" | "bluetooth" if said & (_ON | _OFF) and _is_all(left, _ON | _OFF):
            return Switch(f"{thing} {'off' if off else 'on'}")
        case "screenshot" if _is_all(left, _TAKES | _SCREEN):
            return Switch("screenshot")
        case "bin" if said & _EMPTIES and _is_all(left, _EMPTIES):
            return Switch("empty recycle bin")
        case "brightness":
            return _bright(left)
    return None


def _bright(left: list[str]) -> Switch | None:
    numbers = [word.removesuffix("%") for word in left if word.removesuffix("%").isdigit()]
    others = [word for word in left if not word.removesuffix("%").isdigit()]
    if not _is_all(others, _ON | _UP | _DOWN | _SCREEN) or len(numbers) > 1:
        return None
    more = bool({*others} & _UP) - bool({*others} & _DOWN)
    if numbers and (not more or {"to", "a"} & {*others}):
        return Switch("brightness", str(min(100, int(numbers[0]))))
    return Switch("brightness", f"{'+' if more > 0 else '-'}{numbers[0] if numbers else _STEP}") if more else None


def _is_all(words: Sequence[str], known: frozenset[str] | set[str]) -> bool:
    return all(word in known or word in _AROUND for word in words)
