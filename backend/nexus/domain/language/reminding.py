"""What somebody wants to be reminded of, and when: “remind me tomorrow at 8 to call Youssef”.

The two stand in any order. Behind “that” is only what it is about: in “remind me tomorrow that the exam is on Friday at 9”
the reminder is for tomorrow. Behind “to” there may be more of when: “remind me tomorrow to call Youssef at 8”.
"""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import NamedTuple

from nexus.domain.language.moment import Moment, moment_in
from nexus.domain.language.text import Word, keys, original
from nexus.domain.language.types import Language
from nexus.domain.language.when import duration, unit_minutes

# Behind these stands what is to be done, or what is the case.
_TO = frozenset({"to", "de", "d", "bach", "pour"})
_THAT = frozenset({"that", "que", "qu", "belli", "bli", "belly", ":"})
_LEADS = _TO | _THAT | frozenset(keys("about of , - l il faut 3la"))
_FROM_NOW = frozenset({"in", "dans", "for", "de", "mn", "men", "b3d", "f", "hna", "daba"})
_WAKES = frozenset(keys("wake alarm alarme reveil reveille reveille-moi fiye9ni fey9ni fay9ni fi9ni feye9ni"))

_REMINDERS = frozenset(
    keys(
        "reminder reminders alarm alarms timer timers rappel rappels alarme alarmes reveil reveils minuteur minuteurs"
        " tafkira tadkir tadkira tadkirat lalarm lreminder lrappel mnbh lmnbh monabbih rminder riminder"
        " التذكير التذكيرات المنبه الرابيل الألارم المؤقت"
    )
)
_ENDS = frozenset(
    keys(
        "cancel delete remove stop clear drop annule annuler supprime supprimer enleve enlever efface effacer arrete desactive"
        " 7yed 7eyed 7iyed mse7 lghi elghi annuli 7bes إلغي ألغي حيد مسح لغي"
    )
)
_LISTS = frozenset(
    keys(
        "what what's which show list see check any have do does did are is there my me the i got when next set all of for today"
        " quels quel quelles sont est montre montre-moi affiche liste mes mon les le l ai j ai-je est-ce que qu il y a t-il"
        " prochain chno chnou achno werrini chouf chof goul liya lia dyali dyawli diali 3ndi wach kayn kaynin d dyal chi ga3 li"
        " imta fo9ach tell give have can you please 3afak daba now a an un une"
    )
)
# “What is a reminder?” is no question about one's own.
_OWN = frozenset(
    keys(
        "my any i me have do there show list next mes mon ma liste montre affiche prochain j ai dyali diali 3ndi kayn werrini"
    )
)
_EVERY_ONE = frozenset(keys("all every each everything tous toutes tout ga3 kamlin kolhom kol koulhom"))
_AROUND = _LEADS | frozenset(
    keys(
        "the my this a an one le la les mon ma mes un une ce had dak dyali dyal at for a au du des on in please i set you liya"
        " o'clock lastest last dernier akhir lekher just now daba"
    )
)

# What is said when the time has come and nobody said what for.
GET_UP = {
    Language.ENGLISH: "Time to get up.",
    Language.FRENCH: "C'est l'heure de te lever.",
    Language.DARIJA: "Hada howa lwe9t, fi9.",
}
IT_IS_TIME = {
    Language.ENGLISH: "It is time.",
    Language.FRENCH: "C'est l'heure.",
    Language.DARIJA: "Hada howa lwe9t.",
}


# “An hour before the exam”: what comes behind is looked up in the calendar.
_BEFORE = frozenset(keys("before avant 9bel 9bl qbel gbel 9bal"))
_ARTICLES = frozenset(keys("the my our this a an le la les l mon ma mes notre ce cet cette du d dyal had"))
# “Before he closes”, « avant de partir », `9bel ma nemchi`: that is nothing planned.
_SOMEBODY = frozenset(keys("i you he she it we they je j tu il elle on nous vous ils elles de d que qu nkoun ykoun"))
_DOING = frozenset(keys("going leaving sleeping eating starting closing doing getting coming bed sleep mes toi vous"))
_TOMORROW = re.compile(
    r"\b(?:the day after tomorrow|tomorrow|après-demain|demain|(?:be?3d )?ghe?dd?a|(?:بعد )?غد[اًى]*)\b[ ,،]*",
    re.IGNORECASE,
)
# How long before, when that is left open.
_AHEAD = 30.0


class Reminding(NamedTuple):
    """So many `minutes` from now, or `at` a moment. Both are missing when nobody said when. With `before` it is so many
    minutes before something that is planned, on the day of `at` when one was named."""

    message: str = ""
    minutes: float | None = None
    at: datetime | None = None
    before: str = ""


def asks_which(words: Sequence[Word]) -> bool:
    """“What are my reminders?”, « mes rappels », `chno 3ndi d reminders`."""
    said = {word.key for word in words if not word.is_break and word.key != "?"}
    return bool(said & _REMINDERS and said & _OWN) and said <= _REMINDERS | _LISTS and not said & _ENDS


def takes_back(text: str, words: Sequence[Word]) -> str | None:
    """“Cancel the reminder about the dentist”: which one is meant. “all” is every one of them, and nothing the last one.
    None when it is about something else."""
    said = [word for word in words if not word.is_break]
    if not said or said[0].key not in _ENDS or not any(word.key in _REMINDERS for word in said):
        return None
    if any(word.key in _EVERY_ONE for word in said):
        return "all"
    left = [word for word in said[1:] if word.key not in _REMINDERS | _AROUND]
    return " ".join(original(text, [word]) for word in left)


def is_complete(message: str) -> bool:
    """“Time to get up.” is said as it is. “Call Youssef” is a reminder of something."""
    return message in {*GET_UP.values(), *IT_IS_TIME.values()}


def wakes(words: Sequence[Word]) -> bool:
    """“Wake me up at 7”, « mets un réveil à 7h »: somebody is asleep until then, so it is in the morning."""
    return any(word.key in _WAKES for word in words)


def read(text: str, words: Sequence[Word], now: datetime, early: bool = False) -> Reminding:
    """`words` are those behind “remind me”, and `text` the sentence they are from. `early` is for whoever sleeps."""
    words = list(words)
    if ahead := _ahead_of_something(text, words, now):
        return ahead
    whole = moment_in(words, now, early)
    # « A quarter to nine », `11 d lil`: these belong to the hour, and lead to nothing.
    timed = whole.words if whole else frozenset[int]()
    leads = (at for at, word in enumerate(words) if word.key in _TO | _THAT and at not in timed)
    cut = next(leads, len(words))
    before, behind = words[:cut], words[cut + 1 :]
    told = cut < len(words) and words[cut].key in _THAT
    moment, span = moment_in(before, now, early), duration(before)
    if span and not (moment and moment.exact and min(moment.words) < span[1]):
        return _in_so_long(text, words, span)
    if moment and (moment.exact or told or not (whole and whole.exact)):
        return Reminding(_said(text, [*_without(before, moment), behind]), at=moment.at)
    if told and not moment:
        # “That I have an exam tomorrow at 9”: in time for it, and on that day it is not tomorrow any more.
        about = _said(text, [words])
        in_time = whole.at - timedelta(minutes=_AHEAD) if whole and whole.exact else now
        return Reminding(_TOMORROW.sub("", about), at=in_time) if in_time > now else Reminding(about)
    if whole:
        return Reminding(_said(text, _without(words, whole)), at=whole.at)
    return _in_so_long(text, words, span) if (span := duration(words)) else Reminding(_said(text, [words]))


def _ahead_of_something(text: str, words: list[Word], now: datetime) -> Reminding | None:
    """“To take my laptop 30 minutes before the meeting tomorrow”, `9bel l-imti7an b sa3a`."""
    place = next((at for at, word in enumerate(words) if word.key in _BEFORE), -1)
    if not 0 <= place < len(words) - 1:
        return None
    whole = moment_in(words, now)
    timed = whole.words if whole else frozenset[int]()
    leads = (at for at in range(place + 2, len(words)) if words[at].key in _TO | _THAT and at not in timed)
    cut = next(leads, len(words))
    before, thing, behind = words[:place], words[place + 1 : cut], words[cut + 1 :]
    earlier, minutes = moment_in(before, now), 0.0
    if long := _at_the_end(before):
        minutes, before = long
    elif duration(before) or (earlier and earlier.exact):
        return None  # “in 20 minutes, to call mom before lunch”: that says when
    if not minutes and (long := _at_the_end(thing)):
        minutes, thing = long
    if thing and (thing[0].key in _SOMEBODY or (thing[0].key == "ma" and words[place].key not in {"before", "avant"})):
        return None
    if thing and thing[0].text[:1].isdigit():
        thing = [Word("at", "at", thing[0].start, thing[0].start), *thing]
    when = moment_in(thing, now)
    named = [word for at, word in enumerate(thing) if not (when and at in when.words)]
    while named and named[0].key in _ARTICLES:
        named.pop(0)
    message = _said(text, [before, behind])
    if not named:
        return Reminding(message, at=when.at - timedelta(minutes=minutes or _AHEAD)) if when and when.exact else None
    if named[0].key in _DOING:
        return None
    if when is None:
        when = moment_in([*before, *behind], now)
        message = _said(text, [*_without([*before, *behind], when)]) if when and when.dated else message
    day = when.at if when and when.dated else None
    return Reminding(message, minutes=minutes or _AHEAD, at=day, before=_said(text, [named]))


def _at_the_end(words: list[Word]) -> tuple[float, list[Word]] | None:
    """How long something is that is said last, and what stands before it: “30 minutes”, `b sa3a`, « بساعة »."""
    if not words:
        return None
    found = next((span for at in range(len(words)) if (span := duration(words, at)) and span[2] == len(words)), None)
    minutes, start = (
        (found[0], found[1]) if found else (unit_minutes(words[-1].key.removeprefix("b")) or 0.0, len(words) - 1)
    )
    while start and words[start - 1].key in {"b", "f", "d"}:
        start -= 1
    return (minutes, words[:start]) if minutes else None


def _in_so_long(text: str, words: list[Word], span: tuple[float, int, int]) -> Reminding:
    minutes, start, end = span
    while start and words[start - 1].key in _FROM_NOW:
        start -= 1
    return Reminding(_said(text, [words[:start], words[end:]]), minutes=minutes)


def _without(words: list[Word], moment: Moment) -> list[list[Word]]:
    """What is left on each side of the words that say when."""
    pieces: list[list[Word]] = [[]]
    for at, word in enumerate(words):
        if at in moment.words:
            pieces.append([])
        else:
            pieces[-1].append(word)
    return pieces


def _said(text: str, pieces: Sequence[Sequence[Word]]) -> str:
    """What is left, as it was written, without the words that only led to it."""
    said = []
    for piece in pieces:
        left = list(piece)
        while left and (left[0].is_break or left[0].key in _LEADS):
            left.pop(0)
        while left and (left[-1].is_break or left[-1].key in _LEADS):
            left.pop()
        said.append(original(text, left))
    return " ".join(filter(None, said))
