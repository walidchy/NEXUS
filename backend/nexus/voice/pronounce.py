"""English as it is said in Britain, in the signs that Kokoro reads.

The voice reads sounds and no letters. How a word sounds stands in a list of 190,000 of them, made for this voice
(misaki by hexgrad, Apache-2.0). It knows no program and few names, and it has “open” and not “opened”. So a word that is
not in it is put together from one that is, said letter by letter, or, at last, by the rules of the spelling.

Signs that are not of the phonetic alphabet stand for two sounds: A as in day, I as in time, W as in now, Y as in boy and
Q as in go.
"""

import functools
import re
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

# Names of programs and people that are said another way than they are written, or that nobody would guess.
_SAID = {
    word: sounds
    for line in """
    nexus nˈɛksəs | jarvis ʤˈɑːvɪs | github ɡˈɪthʌb | gitlab ɡˈɪtlab | vite vˈiːt | vscode vˌiː ˈɛs kˌQd | npm ˌɛn pˌiː ˈɛm
    postgres pˈQstɡɹɛs | postgresql pˈQstɡɹɛs kjˌuː ˈɛl | mysql mˌI ˌɛs kjˌuː ˈɛl | sql ˌɛs kjˌuː ˈɛl | redis ɹˈɛdɪs
    mongodb mˈɒŋɡQ dˌiː bˈiː | nginx ˌɛnʤɪn ˈɛks | laravel lˈaɹəvɛl | symfony sˈɪmfəni | django ʤˈaŋɡQ | fastapi fˈɑːst ˌA pˌiː ˈI
    json ʤˈAsᵊn | yaml jˈaməl | wifi wˈI fI | whatsapp wˈɒtsap | spotify spˈɒtɪfI | tiktok tˈɪktɒk | iphone ˈIfQn | ipad ˈIpad
    macos mˈak ˌQ ˈɛs | ios ˌI ˌQ ˈɛs | openai ˌQpᵊn ˌA ˈI | chatgpt ʧˈat ʤˌiː pˌiː tˈiː | shopify ʃˈɒpɪfI | xiaomi ʃˈWmi | huawei hwˈɑːwA
    samsung sˈamsʌŋ | deezer dˈiːzə | anghami aŋɡˈɑːmi | config kˈɒnfɪɡ | repo ɹˈiːpQ | sudo sˈuːduː | gui ɡˈuːi | ok ˌQkˈA
    walid wəlˈiːd | youssef jˈuːsɛf | yousef jˈuːsɛf | mehdi mˈɛdi | rachid ɹaʃˈiːd | karim kəɹˈiːm | khadija kədˈiːʤə
    ayoub ajˈuːb | souad swˈɑːd | ilyas ɪljˈɑːs | oussama uːsˈɑːmə | mohamed məhˈamɪd | mohammed məhˈamɪd | ahmed ˈɑːmɛd
    omar ˈQmɑː | hassan həsˈɑːn | hussein hʊsˈAn | amina amˈiːnə | salma sˈalmə | imane imˈɑːn | yassine jasˈiːn
    younes jˈuːnɛs | nabil nəbˈiːl | achraf ˈaʃɹaf | aziz əzˈiːz | reda ɹˈiːdə | nour nˈʊə | malak mˈalak | rania ɹˈɑːniə
    kenza kˈɛnzə | ghita ɹˈiːtə | othman ˈɒθmɑːn | chyboub ʃˌIbˈuːb | athar aθˈɑː | darija dəɹˈiːʤə | rabat ɹəbˈɑːt
    fes fˈɛz | meknes mɛknˈɛs | oujda ˈuːʤdə | kenitra kənˈiːtɹə | essaouira ˌɛsəwˈIɹə | ensias ˈɛnsiəs | sahbi sˈɑːbi
    """.replace("\n", " | ").split("|")
    if (parts := line.strip().partition(" "))[2] and (word := parts[0]) and (sounds := parts[2])
}
_LETTERS = dict(
    zip(
        "abcdefghijklmnopqrstuvwxyz",
        [
            "A",
            "bˈiː",
            "sˈiː",
            "dˈiː",
            "ˈiː",
            "ˈɛf",
            "ʤˈiː",
            "ˈAʧ",
            "ˈI",
            "ʤˈA",
            "kˈA",
            "ˈɛl",
            "ˈɛm",
            "ˈɛn",
            "ˈQ",
            "pˈiː",
            "kjˈuː",
            "ˈɑː",
            "ˈɛs",
            "tˈiː",
            "jˈuː",
            "vˈiː",
            "dˈʌbᵊljuː",
            "ˈɛks",
            "wˈI",
            "zˈɛd",
        ],
        strict=True,
    )
)
_LETTERS["a"] = "ˈA"
_VOWELS = frozenset("aAɑɐɒæɔəɜɛeiɪIoOQuʊʌWYᵊ")
# What a word is said like before a vowel, and before anything else. Alone, as the last word, it keeps its full sound.
_SMALL = {"the": ("ði", "ðə"), "a": ("ɐ", "ɐ"), "to": ("tʊ", "tə"), "an": ("ən", "ən"), "i": ("ˌI", "ˌI")}
# One spelling, two words. The second sound counts after one of these words.
_TWO = {
    "read": (
        "ɹˈɛd",
        frozenset(
            [
                "have",
                "has",
                "had",
                "was",
                "were",
                "been",
                "be",
                "is",
                "are",
                "i've",
                "you've",
                "they've",
                "we've",
                "already",
            ]
        ),
    ),
    "live": ("lˈɪv", frozenset(["i", "you", "we", "they", "to", "who", "people"])),
    "close": (
        "klˈQz",
        frozenset(
            [
                "to",
                "will",
                "i",
                "can",
                "shall",
                "could",
                "should",
                "would",
                "please",
                "you",
                "and",
                "i'll",
                "then",
                "now",
            ]
        ),
    ),
    "use": ("jˈuːs", frozenset(["the", "no", "any", "in", "of", "its", "for", "this"])),
}

# -- the spelling, for a word that nobody has written down ------------------------------------------------

_RULES = tuple(
    (re.compile(pattern), sounds)
    for pattern, sounds in (
        *((r"tion$", "ʃᵊn"), (r"sion$", "ʒᵊn"), (r"igh", "I"), (r"tch", "ʧ"), (r"dge$", "ʤ"), (r"sch", "ʃ")),
        *((r"ck", "k"), (r"ch", "ʧ"), (r"sh", "ʃ"), (r"ph", "f"), (r"th", "θ"), (r"^wh", "w"), (r"kh", "k")),
        *((r"gh", "ɡ"), (r"qu", "kw"), (r"q", "k"), (r"^kn", "n"), (r"^wr", "ɹ"), (r"ng$", "ŋ"), (r"n(?=[kg])", "ŋ")),
        *((r"ee|ea|ie(?=.)", "iː"), (r"oo|ou|ue$|ew", "uː"), (r"ow", "W"), (r"oa|oe$", "Q"), (r"ai|ay|ei|ey", "A")),
        *((r"oi|oy", "Y"), (r"au|aw", "ɔː")),
        *((r"ar(?![aeiouy])", "ɑː"), (r"or(?![aeiouy])", "ɔː"), (r"er$", "ə"), (r"[eiu]r(?![aeiouy])", "ɜː")),
        *((r"a(?=[bcdfgklmnprstvz]e$)", "A"), (r"i(?=[bcdfgklmnprstvz]e$)", "I"), (r"o(?=[bcdfgklmnprstvz]e$)", "Q")),
        *((r"u(?=[bcdfgklmnprstvz]e$)", "uː"), (r"(?<=.[^aeiou])e$", ""), (r"a$", "ə"), (r"[iy]$", "i"), (r"o$", "Q")),
        *((r"u$", "uː"), (r"^y|y(?=[aeiou])", "j"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"g(?=e)", "ʤ"), (r"^x", "z")),
        *((r"x", "ks"), (r"j", "ʤ"), (r"([bdfglmnprstvz])\1", ""), (r"r", "ɹ"), (r"g", "ɡ")),
        *((r"a", "a"), (r"e", "ɛ"), (r"[iy]", "ɪ"), (r"o", "ɒ"), (r"u", "ʌ"), (r"[a-z]", "")),
    )
)
_LONG = re.compile(r"[iuɑɔɜ]ː|[AIQWY]")
_SOUND = re.compile(r"[iuɑɔɜ]ː|[aAɒɛəɪIiQʌuWY]|ᵊ")


def by_its_spelling(word: str) -> str:
    """What an English speaker would make of a word that he has never seen: “Canzi”, “Zorblat”."""
    sounds, at = "", 0
    while at < len(word):
        for pattern, said in _RULES:
            if found := pattern.match(word, at):
                sounds += said or (found[0] if len(found[0]) == 1 and found[0] not in "aeiou" else "")
                # Of a doubled letter the second one is said.
                at += 1 if found.lastindex else len(found[0])
                break
        else:
            at += 1
    vowels = list(_SOUND.finditer(sounds))
    if not vowels:
        return " ".join(_LETTERS[letter] for letter in word if letter in _LETTERS)
    # The end of a name is said loudest where it is a long one, as in “Rachid”. Otherwise the beginning is.
    last = vowels[-1]
    heavy = len(vowels) > 1 and _LONG.match(last[0]) and last.end() < len(sounds)
    loud = last if heavy else vowels[-2] if len(vowels) > 2 else vowels[0]
    return f"{sounds[: loud.start()]}ˈ{sounds[loud.start() :]}"


# -- numbers ----------------------------------------------------------------------------------------------

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_FIRST = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth"}
_FIRST |= {"twelve": "twelfth"}
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"


def in_words(number: int) -> str:
    if number < 20:
        return _ONES[number]
    if number < 100:
        return _TENS[number // 10] + (f" {_ONES[number % 10]}" if number % 10 else "")
    if number < 1000:
        rest = number % 100
        return f"{_ONES[number // 100]} hundred" + (f" and {in_words(rest)}" if rest else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if number >= size:
            rest = number % size
            joined = f" and {in_words(rest)}" if 0 < rest < 100 else f" {in_words(rest)}" if rest else ""
            return f"{in_words(number // size)} {name}{joined}"
    return str(number)


def _ordinal(number: int) -> str:
    before, _, last = in_words(number).rpartition(" ")
    last = _FIRST.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return f"{before} {last}".strip()


def _year(number: int) -> str:
    first, last = divmod(number, 100)
    if 2000 <= number < 2010 or not last:
        return in_words(number) if number % 1000 < 100 else f"{in_words(first)} hundred"
    return f"{in_words(first)} {'oh ' if last < 10 else ''}{in_words(last)}"


def _clock(found: re.Match[str]) -> str:
    hour, minute = int(found[1]), int(found[2])
    if minute == 0:
        return in_words(hour) + ("" if found[3] else " o'clock" if 0 < hour <= 12 else " hundred")
    return f"{in_words(hour)} {'oh ' if minute < 10 else ''}{in_words(minute)}"


def _figures(said: str) -> str:
    return " ".join(_ONES[int(figure)] for figure in said)


def _plain(found: re.Match[str]) -> str:
    said = found[0]
    # A code or a telephone number is read figure by figure.
    return _figures(said) if (len(said) > 1 and said[0] == "0") or len(said) > 12 else in_words(int(said))


def _after_a_month(found: re.Match[str]) -> str:
    """`December 28, 2026`: the day as “twenty-eighth”, and the year in two halves."""
    day, year = found[2], found[3]
    return " ".join([found[1], *([_ordinal(int(day))] if day else []), *([_year(int(year))] if year else [])])


_MONEY = {"$": "dollars", "€": "euros", "£": "pounds"}
_UNITS = {"km": "kilometres", "cm": "centimetres", "mm": "millimetres", "kg": "kilos", "ms": "milliseconds"}
_UNITS |= {"min": "minutes", "h": "hours", "s": "seconds"}
_Said = str | Callable[[re.Match[str]], str]
_WRITTEN: tuple[tuple[re.Pattern[str], _Said], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), said)
    for pattern, said in (
        (r"\be\.g\.", "for example"),
        (r"\bi\.e\.", "that is"),
        (r"\b((?:[a-z]\.){2,})", lambda found: found[1].replace(".", "").upper()),  # U.S.
        (r"(?<=\d),(?=\d{3}(?!\d))", ""),
        (r"\b(\d{1,2}):(\d{2})(?!\d)(?=(\s*[ap]m\b)?)", _clock),
        (
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\b",
            lambda found: f"the {_ordinal(int(found[1]))} of {found[2]}",
        ),
        (rf"\b({_MONTH})\b(?:\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!:))?(?:,?\s+((?:19|20)\d\d)\b)?", _after_a_month),
        (r"\b(\d+)(?:st|nd|rd|th)\b", lambda found: _ordinal(int(found[1]))),
        # “In 2026”, and not “in 2026 files”.
        (r"\b(in|since|until|by|of|from) ((?:19|20)\d\d)\b(?!\s+\w+s\b)", lambda f: f"{f[1]} {_year(int(f[2]))}"),
        (r"(?<=\d)\s*°\s*c?\b", " degrees"),
        (r"([$€£])\s?(\d[\d.]*)", lambda found: f"{found[2]} {_MONEY[found[1]]}"),
        (r"\bkm/h\b", "kilometres an hour"),
        (r"(?<=\d)\s*(km|cm|mm|kg|ms|min|h|s)\b", lambda found: f" {_UNITS[found[1].lower()]}"),
        (r"\betc\b\.?", "and so on"),
        (r"\bmr\b\.?", "mister"),
        (r"\bdr\b\.?", "doctor"),
        (r"(?-i:\bvs\b)\.?", "versus"),  # and `VS` is the first half of VS Code
        (r"\s&\s", " and "),
        (r"(?<=\d)\s*\+\s*(?=\d)", " plus "),
        (r"\s=\s", " equals "),
        # What stands behind the point is read figure by figure. `index.html`: a dot in the middle of a word is said.
        (r"(?<=\d)(?:\.| point )(\d+)", lambda found: f" point {_figures(found[1])}"),
        (r"(?<=[a-z0-9])\.(?=[a-z])", " dot "),
        (r"\d+", _plain),
    )
)


def written_out(text: str) -> str:
    """Figures, units and short forms as the words that are said for them."""
    for pattern, said in _WRITTEN:
        text = pattern.sub(said, text)
    return text


# -- words -------------------------------------------------------------------------------------------------

_PART = re.compile(r"[A-Za-zÀ-ÿ]+(?:['’][A-Za-z]+)?|[.,!?;:…—()]")
_HUMPS = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


class Pronunciation:
    """The list of words, and what is made of a word that is not in it."""

    def __init__(self, listed: Path) -> None:
        # Kept as it is on the disk: as a table of words it would take seven times the memory.
        self._listed = b"\n" + listed.read_bytes()
        self.word = functools.lru_cache(maxsize=4096)(self._word)

    def __call__(self, text: str) -> str:
        """The sounds of a text, with its commas and full stops: they are what makes the voice rise and rest."""
        parts = _PART.findall(written_out(text).replace("’", "'"))
        said = ""
        for at, part in enumerate(parts):
            if not part[0].isalpha():
                said += part.replace("…", ".")
                continue
            after = parts[at + 1] if at + 1 < len(parts) and parts[at + 1][0].isalpha() else ""
            said += f" {self._in_place(part, parts[at - 1].lower() if at else '', after)}"
        return said.strip()

    def _in_place(self, written: str, before: str, after: str) -> str:
        """A word next to its neighbours: “the end” and “the start”, “I read it” and “I have read it”."""
        word = written.lower()
        if word in _SMALL and after:
            opens = self.word(after).lstrip("ˈˌ")[:1]
            return _SMALL[word][0 if opens in _VOWELS else 1]
        if word in _TWO and before in _TWO[word][1]:
            return _TWO[word][0]
        return self.word(written)

    def _find(self, word: str) -> str:
        if not word or not word.isascii():
            return ""
        at = self._listed.find(f"\n{word} ".encode())
        if at < 0:
            return ""
        end = self._listed.find(b"\n", at + 1)
        return self._listed[at + len(word) + 2 : end if end > 0 else None].decode().replace(" ", "")

    def _known(self, word: str) -> str:
        return _SAID.get(word) or self._find(word)

    def _word(self, written: str) -> str:
        word = written.lower()
        if len(word) > 1 and written.isupper() and word not in _SAID and (len(word) < 4 or not self._find(word)):
            # An abbreviation: `CPU`, `HTML`. A longer one that is in the list is a word that somebody shouts.
            return self.spelled(word)
        if found := self._known(word) or self._with_an_end(word):
            return found
        if len(parts := _HUMPS.split(written)) > 1:
            return " ".join(self.word(part) for part in parts)  # `FileReader`
        if not re.search(r"[aeiouy]", word):
            return self.spelled(word)
        return self._of_two(word) or by_its_spelling(_unaccented(word))

    @staticmethod
    def spelled(word: str) -> str:
        """`HTML`: letter by letter, and the last one is the loudest."""
        letters = [_LETTERS[letter] for letter in word if letter in _LETTERS]
        return " ".join([*(letter.replace("ˈ", "ˌ") for letter in letters[:-1]), *letters[-1:]])

    def _with_an_end(self, word: str) -> str:
        """“Opened”, “gigabytes”, “GitHub's”, “deploying”: a word of the list and what is behind it."""
        for end, stems in _ENDS:
            if not word.endswith(end) or len(word) - len(end) < 2:
                continue
            rest = word[: -len(end)]
            for stem in stems(rest):
                if found := self._known(stem):
                    return found + _ENDING[end](found)
        return ""

    def _of_two(self, word: str) -> str:
        """`backend` is “back” and “end”. The parts are as long as they can be, and none is a scrap."""
        cuts = sorted(range(3, len(word) - 2), key=lambda cut: -min(cut, len(word) - cut))
        for cut in cuts:
            first, last = self._known(word[:cut]), self._known(word[cut:])
            if first and last:
                return first + last.replace("ˈ", "ˌ")
        return ""


def _doubled(rest: str) -> Iterator[str]:
    """`stopp` → `stop`, `mak` → `make`, `open` → `open`."""
    yield rest
    yield rest + "e"
    if len(rest) > 2 and rest[-1] == rest[-2]:
        yield rest[:-1]


def _many(sounds: str) -> str:
    return "s" if sounds[-1] in "ptkfθ" else "ɪz" if sounds[-1] in "szʃʒʧʤ" else "z"


def _past(sounds: str) -> str:
    return "ɪd" if sounds[-1] in "td" else "t" if sounds[-1] in "pkfθʃsʧ" else "d"


def _going_on(sounds: str) -> str:
    # “Storing”: the r that is not said at the end of a word comes back before a vowel.
    return "ɹɪŋ" if sounds.endswith(("ɔː", "ɑː", "ɜː", "ə", "ɛː")) else "ɪŋ"


_ENDS: tuple[tuple[str, Callable[[str], Iterable[str]]], ...] = (
    ("'s", lambda rest: (rest,)),
    ("ies", lambda rest: (rest + "y",)),
    ("es", lambda rest: (rest, rest + "e")),
    ("s", lambda rest: (rest,)),
    ("ied", lambda rest: (rest + "y",)),
    ("ed", _doubled),
    ("ing", _doubled),
    ("er", _doubled),
    ("ly", lambda rest: (rest,)),
    ("ness", lambda rest: (rest,)),
    ("less", lambda rest: (rest,)),
)
_ENDING: dict[str, Callable[[str], str]] = {
    **dict.fromkeys(("'s", "ies", "es", "s"), _many),
    **dict.fromkeys(("ied", "ed"), _past),
    "ing": _going_on,
    "er": lambda sounds: "ɹə" if sounds.endswith(("ɔː", "ɑː", "ɜː", "ə", "ɛː")) else "ə",
    "ly": lambda sounds: "li",
    "ness": lambda sounds: "nəs",
    "less": lambda sounds: "ləs",
}


def _unaccented(word: str) -> str:
    return word.translate(str.maketrans("àâäáçéèêëîïíôöóûüùúñ", "aaaaceeeeiiiooouuuun"))
