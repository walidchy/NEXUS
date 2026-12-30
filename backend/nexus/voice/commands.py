"""What is said to NEXUS itself: wake, rest, be quiet, stop, stay, say it again, speak another way, yes and no.

These are answered from a fixed list, before anything is planned. A sentence that only contains one of them,
such as “stop the backend”, is an order like any other.

Six of them end something, and they are not the same thing:

    quiet   NEXUS stops talking, or waits with what it has to say. What it is doing goes on.
    stop    It stops talking, and what it is doing or asking is cancelled.
    halt    The emergency stop: every plan ends, and every program NEXUS started.
    sleep   The conversation is over. NEXUS waits for its name again.
    away    The same, and its windows close: it was told to turn off, to hide, or to go.
    mute    The microphone is closed, and only a click or the shortcut opens it again.

And one begins something: `wake` is a call without the name, said to a NEXUS that already listens. It answers
as it answers its name. A NEXUS that waits for its name hears only its name.
"""

import re
from typing import Literal

from rapidfuzz.distance import Levenshtein

from nexus.domain.language import arabic
from nexus.domain.language.text import fold, words
from nexus.domain.language.verbs import bones, skeleton

Word = Literal[
    "wake",
    "sleep",
    "away",
    "quiet",
    "stop",
    "halt",
    "mute",
    "yes",
    "no",
    "stay",
    "again",
    "louder",
    "softer",
    "slower",
    "faster",
    "speak_en",
    "speak_fr",
    "speak_ary",
    "speak_same",
]

_SAID: dict[Word, str] = {
    "wake": """wake up|wake|are you there|are you awake|are you listening|you there|can you hear me|do you hear me
        reveille toi|debout|tu es la|t'es la|es tu la|tu m'entends|tu m'ecoutes|tu ecoutes
        fi9|fi9 m3aya|nod|noud|wach nta hna|wach hna|wach katsme3ni|katsme3ni|sme3ni""",
    "sleep": """go to sleep|go back to sleep|sleep|sleep now|that is all|that's all|that will be all|nothing|nothing else
        never mind|nevermind|goodbye|bye|good night|you can go|dismissed|see you later
        stand by|standby|rest|rest now|take a rest|we are done|we're done|i am done|i'm done|that's it
        dors|rendors toi|va dormir|va te coucher|repose toi|c'est tout|ce sera tout|c'est bon|rien|rien d'autre
        laisse tomber|au revoir|bonne nuit|a plus tard
        mets toi en veille|en veille|repose toi maintenant|on a fini|j'ai fini|c'est fini
        n3ess|sir tn3ess|sir n3ess|safi|safi chokran|safe|walo|hadchi li kan|bslama|tsba7 3la khir
        rta7|rte7|sir rta7|salina|salit|khlas""",
    "away": """turn off|turn yourself off|switch off|switch yourself off|shut down|shut yourself down|power down|power off
        close|close yourself|close the window|close your window|hide|hide yourself|go away|leave me|disappear
        eteins toi|eteins|desactive toi|ferme toi|ferme la fenetre|ferme ta fenetre|cache toi|disparais|va t'en
        tfi|tfa|tfi rasek|ttfa|tefi|tefi rasek|sedd rasek|sedd|sedd la fenetre|ghber|khtafi|sir f7alek|sir b7alek""",
    "quiet": """stop talking|stop speaking|be quiet|quiet|silence|shut up|hush|enough talking
        wait|wait a moment|wait a minute|wait a second|hold on|hang on|one moment|one second|let me finish|let me think
        just a second|just a moment
        tais toi|chut|arrete de parler|attends|attends un peu|attends une seconde|une seconde|un instant|laisse moi finir
        attend|attendez|attends un instant|deux secondes
        sket|skout|baraka mn lhedra|baraka mn hedra|tsenna|tsna|sber|blati|blati chwiya|khellini nkemmel
        stenna|tsenna chwiya|tsenna wa7ed d9i9a|wa7ed d9i9a|sber chwiya""",
    "stop": """stop|stop it|stop there|stop that|enough|that's enough|cancel|cancel that|cancel it|cancel this|abort
        arrete|arrete toi|arrete ca|ca suffit|annule|annule ca
        7bes|wqef|w9ef|baraka|7bes dakchi|lghi|lghi dakchi|annuli|annuli dakchi
        habas|hab es|habes|habis|habus|hubs|hbes|habess
        stopped|stopping|stoppy|stopy|stop king|stomp|stomp it|stob|stob it|stup|stap|stub|stoop|stock|stuck|stood|stall""",
    "halt": """stop everything|stop everything you started|stop all of it|stop it all|emergency stop|abort everything
        cancel everything
        arrete tout|arrete tout ce que tu as lance|stoppe tout|annule tout|arret d'urgence
        7bes kolchi|wqef kolchi|w9ef kolchi|we99ef kolchi""",
    "mute": """mute|mute yourself|mute the microphone|mute the mic|mute microphone|mute your microphone|turn off the microphone
        turn the microphone off|turn off the mic|close the microphone|stop listening|stop listening to me|microphone off
        coupe le micro|coupe le microphone|desactive le micro|desactive le microphone|eteins le micro|ferme le micro
        eteins le microphone|n'ecoute plus|arrete d'ecouter
        sedd l micro|sedd lmicro|sedd micro|tfi l micro|tfi lmicro|tfi micro|7yyed l micro|ma tsma3nich""",
    "stay": """keep listening|keep on listening|stay awake|stay with me|stay here|don't go to sleep|do not go to sleep
        don't sleep|keep the conversation open|stay in the conversation
        reste la|reste avec moi|reste a l'ecoute|continue d'ecouter|continue a ecouter|ne dors pas|ne t'endors pas
        b9a m3aya|b9a hna|b9a katsme3|ma tn3esch""",
    "again": """repeat that|repeat|repeat it|say that again|say it again|can you repeat|can you repeat that
        could you repeat that|what did you say|pardon|sorry what|come again|one more time
        repete|repete ca|redis|redis le|redis ca|tu peux repeter|qu'est ce que tu as dit|tu as dit quoi
        3awed|3awed liya|3awedha|ach gelti|chno gelti""",
    "louder": """speak louder|speak up|talk louder|speak a bit louder|a bit louder|raise your voice|i can't hear you
        parle plus fort|parle un peu plus fort|un peu plus fort|monte ta voix|je ne t'entends pas
        hder b jehd|3elli soutek|zid f soutek|ma kansme3kch""",
    "softer": """speak quieter|speak more quietly|speak softer|speak more softly|talk quieter|lower your voice|not so loud
        you are too loud|you're too loud
        parle moins fort|parle un peu moins fort|un peu moins fort|baisse ta voix|tu parles trop fort
        ne99es soutek|hbet soutek|hder b chwiya""",
    "slower": """speak slower|speak more slowly|speak slowly|talk slower|slow down|more slowly|a bit slower
        you speak too fast|you're too fast
        parle plus lentement|parle moins vite|plus lentement|moins vite|ralentis|tu parles trop vite
        hder b te2enni|b te2enni|b chwiya 3lik""",
    "faster": """speak faster|speak more quickly|speak quicker|talk faster|a bit faster|you speak too slowly
        parle plus vite|plus vite|accelere|tu parles trop lentement
        hder b zerba|zreb chwiya""",
    "speak_en": """switch to english|speak english|speak in english|answer in english|reply in english|talk to me in english
        english please|in english
        parle anglais|parle en anglais|reponds en anglais|passe en anglais|en anglais
        hder b l'anglais|hder b lingliziya""",
    "speak_fr": """switch to french|speak french|speak in french|answer in french|reply in french|talk to me in french
        french please|in french
        parle francais|parle en francais|reponds en francais|passe en francais|en francais
        hder b lfransawiya|hder b français""",
    "speak_ary": """switch to darija|speak darija|speak in darija|answer in darija|reply in darija|speak moroccan|speak arabic
        switch to arabic|in darija
        parle darija|parle en darija|reponds en darija|passe en darija|parle arabe|en darija
        hder b darija|hder bdarija|hder b l3arbiya|jawbni b darija""",
    "speak_same": """answer in my language|speak my language|speak the language i speak|same language as me
        automatic language|reponds dans ma langue|parle ma langue|langue automatique
        hder b lougha dyali|jawbni b lougha li kanhder biha""",
    "yes": """yes|yeah|yep|yes please|sure|ok|okay|go ahead|go on|go|do it|do that|allow|allow it|allow them|allow all|allow everything
        proceed|confirm|confirmed|that's right|correct|of course|please do
        oui|ouais|oui vas y|vas y|d'accord|c'est ca|autorise|autorise tout|confirme|je confirme|fais le|bien sur|allez
        iyeh|ah|ih|wakha|yallah|dir|dirha|zid|khdem""",
    "no": """no|nope|no thanks|no thank you|don't|do not|don't do it|refuse|not now
        non|non merci|refuse ca|pas maintenant|surtout pas
        la|lla|la la|blach|ma dirch|ma dirhach""",
}
_WORDS = {
    phrase: word
    for word, phrases in _SAID.items()
    for phrase in (" ".join(re.findall(r"[^\W_]+", fold(part))) for part in re.split(r"[|\n]", phrases))
    if phrase
}
# The hearing drops or changes a letter now and then: “Sto everything you started”. A long phrase that is one
# letter away from one of these is that phrase. A short one is not: “no” and “now” are one letter apart.
_LONG = 12
_LONGER = [phrase for phrase in _WORDS if len(phrase) >= _LONG]
# Politeness and the name of the one who is addressed change nothing.
_AROUND = (
    r"(?:please|now|nexus|jarvis|hey|can you|could you|s il te plait|stp|maintenant|tu peux|3afak|daba"
    r"|thank you|thanks|merci|chokran)"
)
# Neither does what people say around a word that ends something: “okay, you can go to sleep now”, “no, stop it, man”. By
# ten voices in three accents “Okay, go to sleep” was heard sixty times out of sixty, and never obeyed.
_LEADS = (
    r"(?:ok|okay|k|alright|all right|right|well|so|oh|ah|hm+|yes|yeah|yep|no|and|then|but|just|now|please|hey|jarvis|nexus"
    r"|you can(?: just)?|you may|you should|you could|you need to|you have to|can you|could you|will you|would you|go ahead and"
    r"|i want you to|i need you to|i would like you to|i d like you to|i said|i told you to|let s|it s time to|time to|feel free to"
    r"|d accord|bon|ben|alors|allez|oui|non|et|mais|s il te plait|tu peux|tu devrais|vous pouvez|je veux que tu|je t ai dit de"
    r"|safi|wakha|yallah|iwa|ewa|la|daba|3afak|t9der|khassek|bghitek|golt lik|9elt lik|gelt lik)"
)
_TAILS = (
    r"(?:ok|okay|now|right now|then|please|thanks|thank you|nexus|jarvis|sir|man|bro|buddy|mate|my friend|for now|for today"
    r"|for tonight|for a while|a bit|a little|again|already|immediately|maintenant|merci|s il te plait|stp|un peu"
    # “Now”, as an accent has it written.
    r"|no|new|know|knew"
    r"|pour l instant|pour aujourd hui|mon ami|frere|daba|chokran|3afak|chwiya|khoya|a khoya|sahbi|a sahbi|safi)"
)
_FIRST = re.compile(rf"^{_LEADS}\s")
_LAST = re.compile(rf"\s{_TAILS}$")
_ENDING = frozenset({"sleep", "away", "quiet", "stop", "halt", "mute"})
# Behind a yes these say that something is right, and not that the talk is over: “yes, that's it”, « oui, c'est bon ».
_AFFIRMED = frozenset(
    {"that s it", "c est bon", "c est fini", "nothing", "rien", "safi", "safe", "rest", "close", "hide"}
)
_A_YES = re.compile(r"^(?:yes|yeah|yep|oui|ok|okay|wakha|d accord)\s")
# What the hearing makes of “go to sleep” when it is said with an accent, softly, or from the other end of the room: “Good to
# sleep”, “Gotosley”, “Go to slip”. A guess is right for this one: it costs a call, and nothing is lost by it.
_LIKE_SLEEP = re.compile(
    r"^(?:go+d?|got|gut|gotta|goto|good|god)\s?(?:t+o+|do|the|a|into)?\s?(?:the\s|a\s?)?s[lhw](?:e+a?|ea|i|ie|y)"
    r"(?:p+|b|f|ve|y|i)?(?:ing|s|e|y)?$"
)
# What reply language each of these asks for. None is the language the user speaks.
LANGUAGES: dict[str, str] = {"speak_en": "en", "speak_fr": "fr", "speak_ary": "ary", "speak_same": "auto"}


def _unmistakable(spelling: dict[str, set[Word]]) -> dict[str, Word]:
    return {kept: next(iter(found)) for kept, found in spelling.items() if len(found) == 1}


def _spelled(by: "re.Pattern[str] | None" = None) -> dict[str, Word]:
    """The phrases above without their spaces, by what is left of them when the vowels are written another way."""
    found: dict[str, set[Word]] = {}
    for phrase, word in _WORDS.items():
        joined = phrase.replace(" ", "")
        found.setdefault(skeleton(joined) if by is None else bones(joined), set()).add(word)
    return _unmistakable(found)


# Arabic letters leave the short vowels out and tie small words to the next one: `ماتسمعنيش`, `بالسلامة`, `وخا`.
_BY_BONES = _spelled(re.compile(""))
_BY_SKELETON = {kept: word for kept, word in _spelled().items() if len(kept) >= 3}


def command_of(text: str) -> Word | None:
    in_arabic = arabic.is_arabic(text)
    said = (word.key for word in words(text) if not word.is_break) if in_arabic else (fold(text),)
    plain = " ".join(part for key in said for part in re.findall(r"[^\W_]+", key))
    find = _written if in_arabic else _WORDS.get
    if word := find(plain):
        return word
    bare = re.sub(rf"^(?:{_AROUND}\s)+|(?:\s{_AROUND})+$", "", plain)
    word = find(bare) or _all_the_same(bare.split(), in_arabic)
    return word or (None if in_arabic else _ends_it(plain) or _nearly(bare))


def _ends_it(plain: str) -> Word | None:
    """A word that ends something, with whatever people say before and behind it."""
    todo, seen = [plain], set[str]()
    while todo:
        said = todo.pop()
        if said in seen:
            continue
        seen.add(said)
        word = _WORDS.get(said) or ("sleep" if _LIKE_SLEEP.match(said) else None)
        if word in _ENDING and not (said in _AFFIRMED and _A_YES.match(plain)):
            return word
        # Either end may be the one that is too long: “now” leads, and it closes as well.
        todo += [shorter for cut in (_LAST, _FIRST) if (shorter := cut.sub("", said)) != said]
    return None


# Said to somebody who can sleep, be turned off, or talks. “Safi” and “that's it” are said to everybody.
_SENDS_AWAY = re.compile(
    r"\bs[lhw]\w*|[td]os[lh]|\b(?:turn|switch|good ?night|good ?bye|quiet|talking|speaking|shut up|hush)\b"
    r"|dormir|\bdors|rendors|coucher|veille|eteins|bonne nuit|tais|n3e?ss?|tfi|tefi|tsba7|sket|نعس|طفي|سكت"
)


def sends_away(text: str) -> bool:
    """Whether it is sent to rest, told to go or to be quiet, in words that nobody says to anybody else in the room."""
    return command_of(text) in {"sleep", "away", "quiet"} and bool(_SENDS_AWAY.search(fold(text)))


def _nearly(plain: str) -> Word | None:
    """What was heard with one letter missing, added or wrong, if that can only be one thing."""
    if len(plain) < _LONG:
        return None
    close = {_WORDS[phrase] for phrase in _LONGER if Levenshtein.distance(phrase, plain, score_cutoff=1) <= 1}
    return next(iter(close)) if len(close) == 1 else None


def _written(plain: str) -> Word | None:
    """A phrase spelled out of Arabic letters, compared by what both ways of writing keep."""
    joined = plain.replace(" ", "")
    return _WORDS.get(plain) or _BY_BONES.get(bones(joined)) or _BY_SKELETON.get(skeleton(joined))


def _all_the_same(said: list[str], in_arabic: bool = False) -> Word | None:
    """“Yes, go ahead” is two ways to say yes. “Yes, open Chrome” is not only that."""
    find = _written if in_arabic else _WORDS.get
    ends: list[set[Word]] = [set(_SAID)] + [set() for _ in said]
    for begin, reachable in enumerate(ends[:-1]):
        for end in range(begin + 1, min(len(said), begin + 7) + 1) if reachable else ():
            word = find(" ".join(said[begin:end]))
            if word in reachable:
                ends[end].add(word)
    return next(iter(ends[-1])) if said and len(ends[-1]) == 1 else None
