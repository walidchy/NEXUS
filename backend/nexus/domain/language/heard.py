"""What was probably said, where a name was written as another word that sounds like it.

“Close crow” while Chrome is open, “open chat DP”, “clause YouTube”, “the weather in Robat”: whoever writes down what is
heard has met those words more often than the names of programs. Only a spoken sentence goes through here, and only one that
asks for something no name fits. The sentence itself is put right, so the user reads what NEXUS understood.
"""

import re
from collections.abc import Callable, Container, Mapping, Sequence
from functools import lru_cache, partial

from nexus.domain.language.lexicon import FILLER, JOINERS, WAKE_WORDS
from nexus.domain.language.names import Named, Names, names_of
from nexus.domain.language.text import Word, fold, keys, words

# How far a word may be from a name, from 0 for the same sound to 1 for nothing in common, and by how much every other name
# has to be further away. What is open right now is meant sooner than what is not.
_NEAR, _NEAR_OPEN, _NEAR_CLOSED, _APART = 0.2, 0.3, 0.12, 0.06
# The same for the verb before a name that was heard right.
_NEAR_VERB = 0.25
# As much as the first sound of a name may be off.
_LIKE_IT = 0.5
# So many sounds of a name are enough, when it was cut off and no other name begins with them: “open spot”.
_BEGINNING = 4
_LONGEST, _FEW = 4, 3

_OPENS = frozenset(keys("open launch start run show ouvre ouvrir lance lancer demarre demarrer"))
# After these two comes what somebody does as often as a name.
_GOES_ON = frozenset({"stop", "start"})
_CLOSES = frozenset(keys("close quit exit kill stop end ferme fermer quitte quitter arrete arreter"))
# What a verb that was heard wrong may have been.
_VERBS = ("open", "close", "launch", "start", "stop", "ouvre", "ferme", "lance")
# What may stand before the verb.
_BEFORE = (
    FILLER
    | JOINERS
    | {*WAKE_WORDS, "hey", "ok", "okay", "can", "could", "would", "will", "you", "i", "want", "need", "just", "so"}
    | {"yes", "yeah", "no", "peux", "tu", "veux", "je", "que", "vas", "y", "oui", "non", "alors", "bon"}
)
# After one of these comes a thing of this world, and no name: “close the door”, « ferme la porte ».
_A_THING = frozenset(
    keys(
        "the a an my your his her its our their this that these those some any all every it them me "
        "le la les l un une de d du des mon ma mes ton ta tes son sa ses notre nos votre vos ce cette ces ca tout tous"
    )
)
# What follows such a verb in ordinary talk: “close enough”, “open up”, “start again”.
_NO_NAME = frozenset(
    keys(
        "enough again here there now today tomorrow up down off out away over by wide well fast faster slowly friends call range "
        "home work working bien vite plus encore ici"
    )
)
_ENDS = JOINERS | frozenset(keys("in on with for please now to at from dans sur avec pour stp maintenant"))
# What is asked of the thing at hand in two short words, by its sound, when the hearing makes one of them: “closing”, “closy”.
_OF_IT = {
    "Close": re.compile(r"klo[sz][ei]t?"),
    "Open": re.compile(r"op[ei]?n[ei]t?"),
    "Pause": re.compile(r"po[sz][ei]t?"),
    "Play": re.compile(r"pleit?"),
    "Stop": re.compile(r"st[ou]p[ei]t?"),
}
_ASKS_FOR_A_PLACE = re.compile(
    r"(?i)\b(?:weather|temperature|forecast|rain(?:ing)?|snow(?:ing)?|météo|meteo|température|temps)\b"
    r"(?:(?!\b(?:in|at|for|à|a|de|sur)\b)[^.?!])*\b(?:in|at|for|à|a|de|sur)\s+(?P<place>[^\W\d_][^.?!,]*?)"
    r"(?P<rest>\s+(?:today|tomorrow|tonight|now|please|aujourd'hui|demain|ce soir)\b.*)?[\s.?!]*$"
)
# The towns that are asked for most. Any other is looked up as it was written.
PLACES = (
    *(
        "Rabat",
        "Casablanca",
        "Marrakech",
        "Fes",
        "Tangier",
        "Tanger",
        "Agadir",
        "Meknes",
        "Oujda",
        "Kenitra",
        "Tetouan",
    ),
    *("Safi", "Essaouira", "El Jadida", "Beni Mellal", "Nador", "Settat", "Laayoune", "Dakhla", "Ouarzazate", "Ifrane"),
    *(
        "Chefchaouen",
        "Khouribga",
        "Mohammedia",
        "Errachidia",
        "Al Hoceima",
        "Berkane",
        "Taza",
        "Paris",
        "Lyon",
        "Lille",
    ),
    *("Marseille", "Toulouse", "Nice", "Bordeaux", "London", "Madrid", "Barcelona", "Brussels", "Amsterdam", "Berlin"),
    *(
        "Munich",
        "Rome",
        "Milan",
        "Lisbon",
        "Geneva",
        "Zurich",
        "Vienna",
        "Istanbul",
        "Dubai",
        "Doha",
        "Riyadh",
        "Jeddah",
    ),
    *("Mecca", "Medina", "Cairo", "Tunis", "Algiers", "Dakar", "New York", "Montreal", "Toronto", "Boston", "Chicago"),
    *("Los Angeles", "San Francisco", "Tokyo", "Seoul", "Beijing", "Moscow", "Sydney"),
)


def as_meant(
    text: str, names: tuple[Named, ...], open_now: Callable[[], Container[str]] = tuple, home: str = ""
) -> str:
    """The sentence with the name in it that was probably said. The same sentence, where nothing speaks for another one.

    `open_now` tells the labels of the names that stand on the screen, and `home` is where the user lives."""
    return _to_a_name(text, names, open_now) or _in_a_place(text, home) or _of_it(text) or text


def asks_for_a_name(text: str) -> bool:
    """Whether something is to be opened or closed that is called by a name, whatever that is: “close scroll”. “Close the
    door” and “close enough” say nothing like it."""
    _, thing = _asked(text)
    return bool(thing) and len(thing) <= _FEW and thing[0].key not in _NO_NAME


def _asked(text: str) -> tuple[str, list[Word]]:
    """The verb and the words for what is to be opened or closed. No words, where they stand for a thing of this world."""
    said = [word for word in words(text) if not word.is_break]
    start = next((at for at, word in enumerate(said) if word.key not in _BEFORE), len(said))
    if start == len(said) or len(said) - start > _LONGEST + 1 or said[start].key not in _OPENS | _CLOSES:
        return "", []
    verb = said[start].key
    end = next((at for at in range(start + 1, len(said)) if said[at].key in _ENDS), len(said))
    thing = said[start + 1 : end]
    goes_on = verb in _GOES_ON and len(thing) == 1 and re.fullmatch(r"\w{3,}ing", thing[0].key)  # “stop crying”
    return verb, [] if not thing or thing[0].key in _A_THING or goes_on else thing


def _to_a_name(text: str, entries: tuple[Named, ...], open_now: Callable[[], Container[str]]) -> str | None:
    names, (verb, thing) = names_of(entries), _asked(text)
    if not verb:
        return _with_its_verb(text, names)
    if not thing or names.has([word.key for word in thing]):
        return None
    sounds, found = _sounds(entries), None
    if verb in _CLOSES:
        # Nobody closes what is not open, so what stands on the screen is looked through first, and less strictly.
        stands = open_now()
        found = _nearest(thing, {label: ways for label, ways in sounds.items() if label in stands}, _NEAR_OPEN)
    found = found or _nearest(thing, sounds, _NEAR_CLOSED if verb in _CLOSES else _NEAR)
    return _with(text, thing, found) if found else None


def _nearest(thing: Sequence[Word], sounds: Mapping[str, tuple[str, ...]], near: float) -> str | None:
    """The one name that these words sound like."""
    said = "".join(_letters(word.text) for word in thing)
    if len(said) < 2 or not sounds:
        return None
    far = sorted((min(map(partial(_from, said), ways)), label) for label, ways in sounds.items())
    nearest, label = far[0]
    second = next((one for one, other in far[1:] if fold(other) != fold(label)), 1.0)
    if nearest <= near and second - nearest >= _APART:
        return label
    # “Open spot”: the rest of it was lost. YouTube is meant sooner than YouTube Music.
    begins = [
        label for label, ways in sounds.items() if any(len(way) > len(said) and way.startswith(said) for way in ways)
    ]
    shortest = min(begins, key=len, default="")
    alone = all(fold(other).startswith(fold(shortest)) for other in begins)
    return shortest if shortest and alone and (len(said) >= _BEGINNING or said == _letters("you")) else None


def _from(said: str, name: str) -> float:
    """How far what was said is from a name. Its first sound is hardly ever heard wrong, and a short one has to be said as it
    is: “minded” is not Indeed, and “exit” is not X."""
    if _swapped(said[0], name[0]) > _LIKE_IT:
        return 1.0
    return _distance(said, name) * (1 if len(name) > 3 else 2)


def _with_its_verb(text: str, names: Names) -> str | None:
    """“Clause YouTube”: a name that is known, and before it a word or two that sound like opening or closing something."""
    said = [word for word in words(text) if not word.is_break]
    said = said[next((at for at, word in enumerate(said) if word.key not in _BEFORE), len(said)) :]
    if not 1 < len(said) <= _LONGEST + 1:
        return None
    for size in (1, 2):
        verb, thing = said[:size], said[size:]
        while thing and thing[-1].key in _ENDS | FILLER:
            thing = thing[:-1]
        if not thing or not names.has([word.key for word in thing]) or any(word.key in _A_THING for word in verb):
            continue
        heard = "".join(_letters(word.text) for word in verb)
        far = sorted((_distance(heard, _spelled(one)), one) for one in _VERBS)
        if far[0][0] <= _NEAR_VERB and far[1][0] - far[0][0] >= _APART:
            return far[0][1].capitalize() + text[verb[-1].end :]
    return None


def _in_a_place(text: str, home: str) -> str | None:
    found = _ASKS_FOR_A_PLACE.search(text)
    if found is None:
        return None
    place = found["place"].strip()
    known = {name: _spelled(name) for name in dict.fromkeys(filter(None, (home, *PLACES)))}
    if any(fold(place) == fold(name) for name in known) or len(place.split()) > 3 or keys(place)[0] in _A_THING:
        return None
    said = _spelled(place)
    far = sorted((_distance(said, sound) - (0.1 if name == home else 0), name) for name, sound in known.items())
    if far[0][0] > _NEAR or far[1][0] - far[0][0] < _APART or len(said) < 4:
        return None
    return text[: found.start("place")] + far[0][1] + text[found.start("place") + len(place) :]


def _of_it(text: str) -> str | None:
    """“Closing.”, “Posi.”, “Opni.”: “close it”, “pause it” and “open it” with a French accent, which leaves out the last
    sound. Nobody says such a word by itself."""
    said = [word for word in words(text) if not word.is_break and word.key not in _BEFORE]
    if len(said) != 1:
        return None
    sound = _letters(said[0].text).removesuffix("ng")
    verb = next((verb for verb, way in _OF_IT.items() if way.fullmatch(sound)), None)
    return _with(text, said, f"{verb if said[0].text[0].isupper() else verb.casefold()} it") if verb else None


def _with(text: str, instead_of: Sequence[Word], said: str) -> str:
    return text[: instead_of[0].start] + said + text[instead_of[-1].end :]


# -- how a word sounds ------------------------------------------------------------------------

_LETTERS = {
    **{"a": "e", "b": "bi", "c": "si", "d": "di", "e": "i", "f": "ef", "g": "ji", "h": "ec", "i": "ai", "j": "je"},
    **{"k": "ke", "l": "el", "m": "em", "n": "en", "o": "o", "p": "pi", "q": "kyu", "r": "ar", "s": "es", "t": "ti"},
    **{"u": "yu", "v": "vi", "w": "dablyu", "x": "eks", "y": "wai", "z": "zed"},
}
# Words that are not said as they are written.
_IRREGULAR = {
    "you": "yu",
    "youtube": "yutub",
    "two": "tu",
    "to": "tu",
    "too": "tu",
    "one": "wan",
    "who": "u",
    "i": "ai",
}
# Letters as they are said in English and in French, the longest first. `c` is the sound of “ship” and “chip”, `j` of “age”.
_SAID = (
    *(("tion", "cn"), ("eau", "o"), ("sch", "c"), ("tch", "c"), ("chr", "kr"), ("dge", "j")),
    *(
        ("ch", "c"),
        ("sh", "c"),
        ("ph", "f"),
        ("th", "t"),
        ("ck", "k"),
        ("qu", "k"),
        ("wh", "w"),
        ("gh", ""),
        ("dj", "j"),
    ),
    *(("oo", "u"), ("ou", "o"), ("ow", "o"), ("oa", "o"), ("au", "o"), ("aw", "o"), ("ew", "u"), ("ue", "u")),
    *(("ee", "i"), ("ea", "i"), ("ie", "i"), ("ai", "e"), ("ay", "e"), ("ei", "e"), ("ey", "e")),
    *(("ce", "se"), ("ci", "si"), ("cy", "si"), ("ge", "je"), ("gi", "ji"), ("gy", "ji")),
    *(("x", "ks"), ("c", "k"), ("q", "k"), ("h", ""), ("y", "i")),
)
_CONSONANTS = "bcdfgjklmnprstvwz"
_VOWELS = "aeiou"
# What is easily taken for one another, and how little that costs.
_CONFUSED = {
    **dict.fromkeys(("bp", "dt", "gk", "fv", "sz", "cj", "mn"), 0.25),
    **dict.fromkeys(("bv", "fp", "cs", "jz", "lr", "ln", "lw", "rw", "mp", "bm", "mw", "nw", "lm", "wy", "iy"), 0.5),
    **dict.fromkeys(("dn", "nt", "st", "cz", "js", "ct", "dj", "ck", "gj"), 0.6),
    **dict.fromkeys(("ou", "ei", "ae", "ao"), 0.2),
    **dict.fromkeys(("ai", "au", "eo", "eu", "io", "iu"), 0.35),
}


@lru_cache(maxsize=4096)
def _letters(word: str) -> str:
    """One word by its sound. What has no vowel, or is written in capitals, is spelled out: `VS`, `npm`, `GPT`."""
    plain = "".join(re.findall(r"[a-z0-9]+", fold(word)))
    if plain in _IRREGULAR:
        return _IRREGULAR[plain]
    capitals = len(plain) in {2, 3} and word.isupper()
    if (not re.search(r"[aeiouy]", plain) and len(plain) <= 4) or capitals:
        return "".join(_LETTERS.get(letter, letter) for letter in plain)
    out, at = "", 0
    while at < len(plain):
        for written, sound in _SAID:
            if plain.startswith(written, at) and not (written == "y" and at == 0):
                out, at = out + sound, at + len(written)
                break
        else:
            out, at = out + plain[at], at + 1
    if len(out) > 3 and plain.endswith("e") and out.endswith("e") and out[-2] in _CONSONANTS:
        out = out[:-1]
    return re.sub(r"(.)\1+", r"\1", out)


def _spelled(name: str) -> str:
    return "".join(_letters(part) for part in re.findall(r"[^\W_]+", name))


@lru_cache(maxsize=8)
def _sounds(entries: tuple[Named, ...]) -> dict[str, tuple[str, ...]]:
    """Every name by its label, in every way in which it is said."""
    found: dict[str, dict[str, None]] = {}
    for entry in entries:
        ways = found.setdefault(entry.label, {})
        ways.update(dict.fromkeys("".join(map(_letters, name)) for name in entry.names))
    return {label: tuple(way for way in ways if len(way) >= 3) or (_spelled(label),) for label, ways in found.items()}


def _distance(one: str, other: str) -> float:
    """How far two sounds are from one another, for the longer one of them."""
    row = [0.0]
    for sound in other:
        row.append(row[-1] + _alone(sound))
    for at, sound in enumerate(one, 1):
        before, row = row, [row[0] + _alone(sound)]
        last = at == len(one)
        for place, target in enumerate(other, 1):
            row.append(
                min(
                    before[place - 1] + _swapped(sound, target),
                    before[place] + _alone(sound) * (0.6 if place == len(other) else 1),
                    row[-1] + _alone(target) * (0.6 if last else 1),
                )
            )
    return row[-1] / max(len(one), len(other), 1)


def _alone(sound: str) -> float:
    return 0.35 if sound in _VOWELS else 0.45 if sound in "wy" else 0.85


def _swapped(one: str, other: str) -> float:
    return 0.0 if one == other else _CONFUSED.get("".join(sorted(one + other)), 1.0)
