"""What is said to NEXUS itself: rest, be quiet, stop, stay, say it again, speak another way, yes and no.

These are answered from a fixed list, before anything is planned. A sentence that only contains one of them,
such as “stop the backend”, is an order like any other.

Five of them end something, and they are not the same thing:

    quiet   NEXUS stops talking. What it is doing goes on.
    stop    It stops talking, and what it is doing or asking is cancelled.
    halt    The emergency stop: every plan ends, and every program NEXUS started.
    sleep   The conversation is over. NEXUS waits for its name again.
    mute    The microphone is closed, and only a click or the shortcut opens it again.
"""

import re
from typing import Literal

from nexus.domain.language.text import fold

Word = Literal[
    "sleep",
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
    "sleep": """go to sleep|go back to sleep|sleep|sleep now|that is all|that's all|that will be all|nothing|nothing else
        never mind|nevermind|goodbye|bye|good night|you can go|dismissed|see you later
        dors|rendors toi|va dormir|va te coucher|repose toi|c'est tout|ce sera tout|c'est bon|rien|rien d'autre
        laisse tomber|au revoir|bonne nuit|a plus tard
        n3ess|sir tn3ess|sir n3ess|safi|safi chokran|safe|walo|hadchi li kan|bslama|tsba7 3la khir""",
    "quiet": """stop talking|stop speaking|be quiet|quiet|silence|shut up|hush|enough talking
        tais toi|chut|arrete de parler
        sket|skout|baraka mn lhedra""",
    "stop": """stop|stop it|stop there|stop that|enough|that's enough|cancel|cancel that|cancel it|cancel this|abort
        arrete|arrete toi|arrete ca|ca suffit|annule|annule ca
        7bes|wqef|w9ef|baraka|7bes dakchi|lghi|lghi dakchi""",
    "halt": """stop everything|stop everything you started|stop all of it|stop it all|emergency stop|abort everything
        cancel everything
        arrete tout|arrete tout ce que tu as lance|stoppe tout|annule tout|arret d'urgence
        7bes kolchi|wqef kolchi|w9ef kolchi""",
    "mute": """mute|mute yourself|mute the microphone|mute the mic|mute microphone|mute your microphone|turn off the microphone
        turn the microphone off|turn off the mic|close the microphone|stop listening|stop listening to me|microphone off
        coupe le micro|coupe le microphone|desactive le micro|desactive le microphone|eteins le micro|ferme le micro
        eteins le microphone|n'ecoute plus|arrete d'ecouter
        sedd l micro|sedd lmicro|tfi l micro|tfi lmicro|7yyed l micro|ma tsma3nich""",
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
# Politeness and the name of the one who is addressed change nothing.
_AROUND = (
    r"(?:please|now|nexus|jarvis|hey|can you|could you|s il te plait|stp|maintenant|tu peux|3afak|daba"
    r"|thank you|thanks|merci|chokran)"
)
# What reply language each of these asks for. None is the language the user speaks.
LANGUAGES: dict[str, str] = {"speak_en": "en", "speak_fr": "fr", "speak_ary": "ary", "speak_same": "auto"}


def command_of(text: str) -> Word | None:
    plain = " ".join(re.findall(r"[^\W_]+", fold(text)))
    if plain in _WORDS:
        return _WORDS[plain]
    bare = re.sub(rf"^(?:{_AROUND}\s)+|(?:\s{_AROUND})+$", "", plain)
    return _WORDS.get(bare) or _all_the_same(bare.split())


def _all_the_same(words: list[str]) -> Word | None:
    """“Yes, go ahead” is two ways to say yes. “Yes, open Chrome” is not only that."""
    ends: list[set[Word]] = [set(_SAID)] + [set() for _ in words]
    for begin, reachable in enumerate(ends[:-1]):
        for end in range(begin + 1, min(len(words), begin + 7) + 1) if reachable else ():
            word = _WORDS.get(" ".join(words[begin:end]))
            if word in reachable:
                ends[end].add(word)
    return next(iter(ends[-1])) if words and len(ends[-1]) == 1 else None
