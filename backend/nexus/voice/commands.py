"""What is said to NEXUS itself: rest, stop, close the microphone, yes and no.

These are answered from a fixed list, before anything is planned. A sentence that only contains one of them,
such as “stop the backend”, is an order like any other.
"""

import re
from typing import Literal

from nexus.domain.language.text import fold

Word = Literal["sleep", "stop", "mute", "yes", "no"]

_SAID: dict[Word, str] = {
    "sleep": """go to sleep|go back to sleep|sleep|sleep now|that is all|that's all|that will be all|nothing|nothing else
        never mind|nevermind|goodbye|bye|good night|you can go|dismissed|see you later
        dors|rendors toi|va dormir|va te coucher|repose toi|c'est tout|ce sera tout|c'est bon|rien|rien d'autre
        laisse tomber|au revoir|bonne nuit|a plus tard
        n3ess|sir tn3ess|sir n3ess|safi|safi chokran|safe|walo|hadchi li kan|bslama|tsba7 3la khir""",
    "stop": """stop|stop it|stop talking|stop there|be quiet|quiet|silence|enough|that's enough|shut up|cancel|cancel that|cancel it
        arrete|arrete toi|arrete ca|tais toi|chut|ca suffit|annule|annule ca
        7bes|wqef|w9ef|sket|baraka|7bes dakchi""",
    "mute": """mute|mute yourself|mute the microphone|mute the mic|mute microphone|mute your microphone|turn off the microphone
        turn the microphone off|turn off the mic|close the microphone|stop listening|stop listening to me|microphone off
        coupe le micro|coupe le microphone|desactive le micro|desactive le microphone|eteins le micro|ferme le micro
        eteins le microphone|n'ecoute plus|arrete d'ecouter
        sedd l micro|sedd lmicro|tfi l micro|tfi lmicro|7yyed l micro|ma tsma3nich""",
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
    for phrase in (" ".join(re.findall(r"[^\W_]+", part)) for part in re.split(r"[|\n]", phrases))
    if phrase
}
# Politeness and the name of the one who is addressed change nothing.
_AROUND = r"(?:please|now|nexus|jarvis|hey|s il te plait|stp|maintenant|3afak|daba|thank you|thanks|merci|chokran)"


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
        for end in range(begin + 1, min(len(words), begin + 6) + 1) if reachable else ():
            word = _WORDS.get(" ".join(words[begin:end]))
            if word in reachable:
                ends[end].add(word)
    return next(iter(ends[-1])) if words and len(ends[-1]) == 1 else None
