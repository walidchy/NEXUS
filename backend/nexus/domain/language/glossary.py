"""What the words of Darija mean, for a model that was taught little of it.

A model that runs on a laptop reads French and English well and Darija badly. Given the words of the sentence with
their meaning beside it, it does what was asked instead of guessing. This is a dictionary and no grammar: it
decides nothing, and a word that is not in it is left to the model.

The words of a request are here. The other words of a day, from the sky to the tea, are in `darija`.
"""

import re
from collections.abc import Callable

from nexus.domain.language import arabic, darija
from nexus.domain.language.people import person
from nexus.domain.language.text import words
from nexus.domain.language.verbs import bones, skeleton

# What somebody asks for. These also come with the letter of who does it: `t9elleb`, `نحل`, `kan9leb`.
_ACTS = {
    "make, create": "sawb sayeb saweb",
    "do, make": "dir dirli derti dert drti dart diri dirou derna",
    "run, start": "khdem khedem kheddem lansi lanci demari dmari",
    "open": "7ell 7el 7elli fte7",
    "close": "sedd sed ghle9",
    "put": "7ett 7et 7ott 7ot",
    "remove": "7yed 7iyed 7eyed zewwel zowel",
    "delete": "mse7 mes7 msse7 m7i m7a me7i",
    "search": "9elleb 9eleb 9lb",
    "search, or turn into": "9leb",
    "find": "l9a l9ali l9it l9iti l9ina",
    "read": "9ra 9rali 9rit 9riti 9rina",
    "write": "kteb ktebli",
    "send": "sift sifet",
    "answer": "jaweb jawb jaob",
    "change": "bedel beddel",
    "move, or convert": "7ewwel 7ewel",
    "copy": "nsekh nse5 copi copier",
    "sort, put in order": "nedem neddem rangi organizi",
    "bring back, restore": "rejje3 rejja3",
    "take out": "kherrej kherej khrrej",
    "make bigger": "kebber keber",
    "make smaller": "sgher segher seghher",
    "make empty": "khwi khewwi",
    "download, or put down": "nezzel nezel",
    "remove a program": "desinstali desinstaller",
    "move or copy": "nqel n9el nta9el",
    "give the name": "semmi smmi smi",
    "show": "werri wri werrini wrini",
    "tell": "gol goul goli goulli golha golih golhom",
    "give me": "3tini 3tiwni",
    "give": "3ti 3ta 3tih 3tiha",
    "get, bring": "jib jibli",
    "add up, gather": "jme3 jma3",
    "count, work out": "7seb 7sebli",
    "compare": "9aren 9arni",
    "explain": "chre7 cher7 chra7 fesser",
    "translate": "terjem terjmi",
    "sum up": "lekhess lkhess",
    "pay": "khelles nkhelles nkhlles tkhelles",
    "look at": "chof chouf choufli",
    "switch off": "tfi",
    "switch on": "ch3el",
    "stop": "7bes wqef w9ef",
    "finish, go on": "kemmel",
    "start": "bda",
    "try": "jerreb jereb 7awel",
    "know": "3ref",
}
_MEANS = {
    **_ACTS,
    "what": "chno chnou chnowa ach achno achnou",
    "where": "fin fayn fen",
    "how much, how many": "ch7al chhal",
    "why": "3lach 3lah",
    "how": "kifach kifah",
    "is it that": "wach",
    "who": "chkoun",
    "when": "imta fo9ach emta",
    "I want": "bghit brit kanbghi",
    "we want": "bghina brina",
    "I want you to": "bghitek britek",
    "will": "ghadi gha",
    "come on": "yallah yalah",
    "please": "3afak 3afakom",
    "I have to": "khassni",
    "we have to": "khassna",
    "you have to": "khassek khassk",
    "it is necessary": "khass",
    "can I, I can": "n9der n9dar nqder",
    "can you": "t9der t9dar tqder",
    "make, fix": "9ad 9added",
    "running, working": "khddam khedam kheddam",
    "add, more": "zid zidli",
    "less, lower": "n9es ne99es",
    "the rent": "lkra kra",
    "remind me": "fekkerni fekerni",
    "for me": "liya lia",
    "for him": "lih",
    "for her": "liha",
    "with, by": "b",
    "named": "smito smiytha smiyto smiya",
    "of": "dyal dial",
    "my": "dyali diali",
    "your": "dyalek dyalk",
    "in": "f fi",
    "to": "l",
    "and": "w ou",
    "with": "m3a",
    "from": "mn men",
    "without": "bla",
    "on, about": "3la",
    "that, which": "li lli",
    "that": "dak dik",
    "that, what was said": "dakchi",
    "this": "had hada hadi hadchi",
    "if": "ila",
    "but": "walakin",
    "because": "7it 7itach",
    "so that": "bach",
    "until, also": "7ta",
    "before": "9bel",
    "after": "be3d b3d mora",
    "there is": "kayn kayna kaynin",
    "there is not": "makaynch",
    "now": "daba",
    "today": "lyoum lyom",
    "tomorrow": "ghedda ghda",
    "yesterday": "lbare7 lbar7",
    "day": "nhar",
    "week": "simana",
    "month": "chher chhar",
    "year": "3am",
    "morning": "sba7",
    "evening": "3chiya",
    "night": "lila lilt llila lilat",
    "minute": "d9i9a",
    "minutes": "d9ay9 d9aye9",
    "hour, clock": "sa3a",
    "the time": "lwe9t lwa9t",
    "new": "jdid jdida",
    "old": "9dim 9dima",
    "big": "kbir kbira",
    "small": "sghir sghira",
    "the first": "luwwel lowwel lewwel",
    "the last": "lakher lekher",
    "more, most": "kter ktar aktar akter aktr",
    "best": "a7sen",
    "good": "mezyan mzyan",
    "wrong, a mistake": "ghalat lghalat",
    "problem": "mochkil mochkila lmochkil",
    "slow, heavy": "t9il t9ila",
    "the computer": "lpc pisi bisi lbisi bisy",
    "everything": "kolchi koulchi",
    "all": "ga3",
    "some, a": "chi",
    "one, a": "wa7ed we7da wahda wa7da",
    "a lot": "bzaf bezzaf",
    "kind, type": "no3 nou3 now3 naw3",
    "kinds": "anwa3",
    "double, there twice": "mkerrer mkerrera mkerrin tkerrer tkerrerou kaytkerrer",
    "file": "fichi",
    "files": "fichiyat fichiyet milafat",
    "folders": "dossiyat dosiyat",
    "the background": "fond lfond khelfiya",
    "copy, version": "noskha nskha noss5a",
    "owner of": "moul mol moula",
    "to the owner of": "lmoul lmol lmoula",
    "OK": "wakha waxa",
    "money": "flous lflous",
    "price": "taman ttaman",
    "the capital": "l3asima",
    "Morocco": "lmaghrib l-maghrib",
    "the weather": "ljew ljaw",
    "picture": "tswira teswira",
    "pictures": "tsawer tsawr",
    "work": "khdma khedma",
    "question": "so2al sou2al",
    "answer me": "jawbni jawebni jaobni",
    "said": "gal galt galet galou 9al 9alt",
    "she wants": "bghat baghya",
    "ready": "wajed wajd wajda wajdin",
    "two days": "yomayn youmayn yomin",
    "e-mail": "mail lmail limayl mil lmil imil iimil iimayl aimil",
    "the desktop": "lbureau",
    "I have": "3ndi",
    "you have": "3ndek",
}
_OURS = {word: meaning for meaning, said in _MEANS.items() for word in said.split()}
_DAILY = darija.read(darija.ACTS) | darija.read(darija.WORDS)
_DOING = frozenset(_ACTS) | frozenset(darija.read(darija.ACTS).values())


def _only_one(words: dict[str, str], shape: Callable[[str], str], letters: int = 0) -> dict[str, str]:
    """The shapes that belong to one meaning alone."""
    found: dict[str, set[str]] = {}
    for word, meaning in words.items():
        if len(shape(word)) >= letters:
            found.setdefault(shape(word), set()).add(meaning)
    return {key: next(iter(meanings)) for key, meanings in found.items() if len(meanings) == 1}


# From the surest to the least: a word as it is listed, then what is left of it without its vowels. The words of a
# request come before the others each time.
_LOOKS: list[tuple[dict[str, str], Callable[[str], str]]] = [
    (_OURS, str),
    (_DAILY, str),
    (_only_one(_OURS, bones), bones),
    (_only_one(_DAILY, bones), bones),
    (_only_one(_OURS, skeleton, 3), skeleton),
    (_only_one(_DAILY, skeleton, 3), skeleton),
]
_WHO = re.compile(r"^(?:gha|ka)?[nty](?=.{2})")
_NOW = re.compile(r"^(?:gha|ka|ta)(?=.{3})")
# “It” and “them” at the end of an act: `mse7ha`, `beddelhom`.
_WHOM = (("hom", " them"), ("ha", " it"), ("ih", " it"), ("eh", " it"), ("h", " it"), ("o", " it"))
# Nobody answers a thing: `jawbo` is “answer him”.
_TO_PEOPLE = frozenset({"answer", "ask", "help", "wait"})
# What was done: `ktebt`, `mse7ti`, `7ettina`, `siftou`.
_DONE = re.compile(r"(?:ina|iti|it|iw|tou|tiw|ti|at|na|ou|w|t)$")
_NOT = re.compile(r"^ma[- ]?(.{3,})ch$")
# “The”, and the small words that Arabic letters write together with the next one: `flmdina`, `فالمدينة`.
_BEFORE = [("fl", "in the "), ("bl", "with the "), ("wl", "and the "), ("l", "the "), ("f", "in "), ("w", "and ")]


# The same letter before a name: « لسارة » is “to Sara”.
_BEFORE_A_NAME = {"l": "to ", "w": "and ", "b": "with ", "f": "in "}


def _named(word: str) -> str:
    """Somebody's name, written the way a model knows it. A name is surer than a word that only looks like it."""
    if name := person(word):
        return f"{name} (a name)"
    name = person(word[1:]) if word[:1] in _BEFORE_A_NAME else ""
    return f"{_BEFORE_A_NAME[word[0]]}{name} (a name)" if name else ""


def _listed(word: str) -> str | None:
    return next((found for meanings, shape in _LOOKS if (found := meanings.get(shape(word)))), None)


def _exactly(word: str) -> str | None:
    """An act as it is listed, or with other vowels. Three consonants alone can be found in anything."""
    found = _OURS.get(word) or _DAILY.get(word) or _BY_BONES.get(bones(word))
    return found if found in _DOING else None


def _act(word: str) -> str | None:
    """`nkteb`, `kan9leb`, `ghatsift`: an act with the letters of who does it, and when."""
    for before in (_WHO, _NOW):
        act = before.sub("", word)
        if act != word and (found := _listed(act)) in _DOING:
            return found
    return None


def meaning_of(word: str) -> str | None:
    """`bghit`, `brit` and `بغيت` are one word, and so are `kteb`, `ktb` and `كتب`."""
    if found := _OURS.get(word) or _DAILY.get(word) or _named(word) or _listed(word):
        return found
    if found := _act(word):
        return found
    for letters, whom in _WHOM:
        rest = word.removesuffix(letters)
        if rest != word and len(rest) >= 3 and (found := _act(rest) or (_exactly(rest) if len(rest) >= 3 else None)):
            return found + (
                whom if found not in _TO_PEOPLE or letters == "hom" else " her" if letters == "ha" else " him"
            )
    rest = _DONE.sub("", word)
    if rest != word and len(rest) >= 3 and (found := _exactly(rest)):
        return found
    if (without := _NOT.match(word)) and (found := meaning_of(without[1])):
        return f"not {found}"
    for letters, meaning in _BEFORE:
        rest = word.removeprefix(letters)
        # Only a word that is listed as it stands: three consonants can be found in anything.
        if (
            rest != word
            and len(rest) >= 3
            and (found := _OURS.get(rest) or _DAILY.get(rest) or _BY_BONES.get(bones(rest)))
        ):
            return meaning + found
    return None


_BY_BONES = _LOOKS[3][0] | _LOOKS[2][0]


def unknown(sentence: str) -> list[str]:
    """The words of a Darija sentence that this list does not know, as they were written. A model that has never heard of
    `selgina` wrote “milk” for it, and it is better kept than guessed."""
    found = []
    for word in words(sentence):
        latin = word.key if arabic.is_arabic(word.text) else word.text.lower()
        if (
            len(latin) >= 4
            and not word.is_break
            and not re.search(r"\d{2,}|[./\\]", word.text)
            and not meaning_of(latin)
        ):
            found.append(word.text)
    return list(dict.fromkeys(found))


def meanings(sentence: str) -> str:
    """The words of a Darija sentence that are known, each with its meaning, in the order they were said."""
    known: dict[str, str] = {}
    denied = False
    said = words(sentence)
    for index, word in enumerate(said):
        if word.key == "m3a" and index + 1 < len(said) and said[index + 1].text[:1].isdigit():
            known[f"{word.text} {said[index + 1].text}"] = "at that hour"
            continue
        # A capital letter in the middle of a sentence is a name the user gave (“Khdma”), not a word.
        name = word.start > 0 and word.text[:1].isupper()
        if word.is_break or name or word.text in known or re.search(r"\d{2,}|[./\\]", word.text):
            continue
        latin = word.key if arabic.is_arabic(word.text) else word.text.lower()
        if denied and latin.endswith("ch"):
            # `ma t9rach`: the word before said "not", and this one ends it.
            latin = latin.removesuffix("ch")
        denied = latin == "ma"
        if meaning := meaning_of(latin):
            known[word.text] = meaning
    return ", ".join(f"{said} = {meaning}" for said, meaning in known.items())
