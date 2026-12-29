"""One rough spelling for words that are pronounced alike, in English and in French."""

import re

from nexus.domain.language.text import fold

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
    """`Crome`, `Krom` and `Chrome` all become `krom`."""
    joined = []
    for word in re.findall(r"[a-z0-9]+", fold(text).replace("postgresql", "postgres")):
        for pattern, replacement in _SOUNDS:
            word = pattern.sub(replacement, word)
        joined.append(word)
    return re.sub(r"(.)\1+", r"\1", "".join(joined))


_VOWELS = "aeiouy"
# Letters that a name in Arabic script cannot tell apart, brought to one.
_SAME = tuple(
    (re.compile(pattern), letter)
    for pattern, letter in (
        *((r"tion", "sn"), (r"x", "ks"), (r"ph|v", "f"), (r"p", "b"), (r"sch|sh|ch(?!r)", "s"), (r"c(?=[eiy])", "s")),
        *(
            (r"wh", "w"),
            (r"chr", "kr"),
            (r"gh|dj|j|g|q|9|kh|ck|c(?![eiyc])", "k"),
            (r"th", "t"),
            (r"z", "s"),
            (r"7", "h"),
        ),
        *((r"(?<=.)[aeiouwy3']+", ""), (r"^[aeiou3']+", ""), (r"(.)\1+", r"\1")),
    )
)


def alike(word: str, name: str) -> bool:
    """Whether a word of a sentence is this name, spelled another way: `ahmad`, `a7md` and Ahmed. Three consonants tell a
    name from other words, and two do not: « je serai » is about no Sara, and `salam` is no Salma."""
    word, name = fold(word), fold(name)
    same = len(sound := bones(name)) >= 3 and bones(word) == sound
    return word == name or (
        same and _is_open(word[:1]) == _is_open(name[:1]) and _is_open(word[-1:]) == _is_open(name[-1:])
    )


def _is_open(letter: str) -> bool:
    return letter in _VOWELS


def bones(name: str) -> str:
    """The consonants of a name: `يوتوب`, `yutub` and `YouTube` are all `ytb`."""
    word = "".join(re.findall(r"[a-z0-9]+", fold(name)))
    for pattern, letter in _SAME:
        word = pattern.sub(letter, word)
    return word
