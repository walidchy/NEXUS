"""What the words of Darija mean, for a model that was taught little of it.

A model that runs on a laptop reads French and English well and Darija badly. Given the words of the sentence with
their meaning beside it, it does what was asked instead of guessing. This is a dictionary and no grammar: it
decides nothing, and a word that is not in it is left to the model.
"""

import re

from nexus.domain.language import arabic
from nexus.domain.language.text import words
from nexus.domain.language.verbs import bones, skeleton

# What somebody asks for. These also come with the letter of who does it: `t9elleb`, `نحل`, `kan9leb`.
_ACTS = {
    "make, create": "sawb sayeb saweb",
    "do, make": "dir dirli",
    "run, start": "khdem khedem kheddem",
    "open": "7ell 7el 7elli fte7",
    "close": "sedd sed",
    "put": "7ett 7et",
    "remove": "7yed 7iyed 7eyed",
    "delete": "mse7 mes7",
    "search": "9elleb 9eleb 9leb",
    "find": "l9a l9ali",
    "read": "9ra 9rali",
    "write": "kteb ktebli",
    "send": "sift sifet",
    "change": "bedel beddel",
    "move": "7ewwel 7ewel",
    "copy": "nqel n9el",
    "show": "werri wri werrini wrini",
    "tell": "gol goul goli goulli",
    "give me": "3tini",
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
    "go on, finish": "kemmel",
    "start": "bda",
    "try": "jerreb jereb",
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
    "less": "n9es ne99es",
    "the rent": "lkra kra",
    "remind me": "fekkerni fekerni",
    "for me": "liya lia",
    "for him": "lih",
    "for her": "liha",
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
    "after": "be3d mora",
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
    "more, most": "kter ktar",
    "best": "a7sen",
    "good": "mezyan mzyan",
    "wrong, a mistake": "ghalat lghalat",
    "problem": "mochkil mochkila lmochkil",
    "slow, heavy": "t9il t9ila",
    "the computer": "lpc pisi bisi lbisi bisy",
    "everything": "kolchi koulchi",
    "all": "ga3",
    "some, a": "chi",
    "one, a": "wa7ed we7da",
    "a lot": "bzaf bezzaf",
    "money": "flous lflous",
    "price": "taman ttaman",
    "the capital": "l3asima",
    "Morocco": "lmaghrib l-maghrib",
    "the weather": "ljew ljaw",
    "picture": "tswira teswira",
    "pictures": "tsawer tsawr",
    "work": "khdma khedma",
    "question": "so2al sou2al",
    "answer": "jaweb jawbni",
    "the desktop": "lbureau",
    "I have": "3ndi",
    "you have": "3ndek",
}
_KNOWN = {word: meaning for meaning, said in _MEANS.items() for word in said.split()}


def _only_one(spelling: list[tuple[str, str]]) -> dict[str, str]:
    """The spellings that belong to one meaning alone."""
    found: dict[str, set[str]] = {}
    for key, meaning in spelling:
        found.setdefault(key, set()).add(meaning)
    return {key: next(iter(meanings)) for key, meanings in found.items() if len(meanings) == 1}


_BY_BONES = _only_one([(bones(word), meaning) for word, meaning in _KNOWN.items()])
_BY_CONSONANTS = _only_one([(skeleton(word), meaning) for word, meaning in _KNOWN.items() if len(skeleton(word)) >= 3])


_WHO = re.compile(r"^(?:gha|ka)?[nty](?=.{2})")


def meaning_of(word: str) -> str | None:
    """`bghit`, `brit` and `بغيت` are one word, and so are `kteb`, `ktb` and `كتب`."""
    if found := _KNOWN.get(word) or _BY_BONES.get(bones(word)) or _BY_CONSONANTS.get(skeleton(word)):
        return found
    act = _WHO.sub("", word)
    found = _KNOWN.get(act) or _BY_BONES.get(bones(act)) if act != word else None
    return found if found in _ACTS else None


def meanings(sentence: str) -> str:
    """The words of a Darija sentence that are known, each with its meaning, in the order they were said."""
    known: dict[str, str] = {}
    for word in words(sentence):
        # A capital letter in the middle of a sentence is a name the user gave (“Khdma”), not a word.
        name = word.start > 0 and word.text[:1].isupper()
        if word.is_break or name or word.text in known or re.search(r"\d{2,}|[./\\]", word.text):
            continue
        latin = word.key if arabic.is_arabic(word.text) else word.text.lower()
        if meaning := meaning_of(latin):
            known[word.text] = meaning
    return ", ".join(f"{said} = {meaning}" for said, meaning in known.items())
