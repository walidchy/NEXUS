"""“I have to call Youssef tomorrow at 8, don't let me forget it”: a reminder that is asked for the other way round.

The sentence is said again with “remind me” in it, in the same language, and read like every other one.
"""

import re

_ASKED = r"(?:(?:hey|ok|okay|please|pls|jarvis|nexus|stp|svp|3afak|عافاك|جارفيس)\b[\s,،]*)*"
_IT = r"(?: (?:it|that|this|about (?:it|that|this)))?"
_NOT_TO_FORGET = "|".join(
    (
        rf"(?:do not|don['’]?t) let me forget{_IT}",
        rf"make sure (?:that )?i (?:do not|don['’]?t|won['’]?t) forget{_IT}",
        r"ne me laisse(?:z)? pas (?:l['’])?oublier(?: ça| ca| cela)?",
        r"(?:fais en sorte |assure-toi |pour )?que je n(?:e l)?['’]oublie pas(?: ça| ca| cela)?",
        r"ma ?t?khell?inich? n[ae]n?sa(?:h|ha)?",
        r"bach ma ?n[ae]nsa(?:h|ha)?ch",
        r"م?ا? ?ت?خلي?ني?ش ننس[ىاي]?(?:ه|ها)?",
        r"باش ?م?ا? ?ننسا?(?:ه|ها)?ش",
    )
)
_FIRST = re.compile(rf"^(?P<call>\W*{_ASKED})(?:{_NOT_TO_FORGET})\b(?=.*\w)", re.IGNORECASE)
_LAST = re.compile(
    rf"^(?P<head>.*?\w)[\s,،.;!]+(?:(?:and|so|et|w|o|و)\s*)?{_ASKED}(?:{_NOT_TO_FORGET})[\s,،.!]*{_ASKED}[\s.!]*$",
    re.IGNORECASE | re.DOTALL,
)
# What somebody has to do, in the words of the three languages, and how the same is asked for.
_TO_DO = tuple(
    (re.compile(rf"^(?P<call>\W*{_ASKED})(?:{has_to})\s*(?P<act>\w.*)$", re.IGNORECASE | re.DOTALL), asked)
    for has_to, asked in (
        (
            r"i (?:have|need|ought|want) to|i(?:['’]?ve| have) got to|i (?:must|should|gotta|will)|i['’]ll",
            "remind me to ",
        ),
        (r"je (?:dois|vais|veux|voudrais)|j['’]ai besoin d['’e]?|il me faut|faut", "rappelle-moi de "),
        (r"il faut que j(?:e |['’])", "rappelle-moi de "),
        (r"(?:ana )?(?:khass?ni|khess?ni|lazem|lazmni|ghadi|bghit)", "fekkerni "),
        (r"(?:أنا |انا )?(?:خاصني|خصني|لازم|لازمني|غادي|بغيت)", "فكرني "),
    )
)
_ARABIC = re.compile(r"[\u0620-\u06ff]")
_THAT = (
    (_ARABIC, "فكرني بلي "),
    (re.compile(r"\b(?:je|j['’]ai|le|la|les|mon|ma|est|un|une|du|des)\b", re.I), "rappelle-moi que "),
)
_BEHIND_IL_FAUT_QUE = re.compile(r"il faut que j", re.IGNORECASE)
_INFINITIVES = {
    "appelle": "appeler",
    "rappelle": "rappeler",
    "envoie": "envoyer",
    "paie": "payer",
    "paye": "payer",
    "fasse": "faire",
    "aille": "aller",
    "prenne": "prendre",
    "sorte": "sortir",
    "parte": "partir",
    "achète": "acheter",
    "finisse": "finir",
    "rende": "rendre",
    "réponde": "répondre",
    "écrive": "écrire",
    "mette": "mettre",
    "sois": "être",
    "lise": "lire",
    "voie": "voir",
}


def turned_round(text: str) -> str:
    """The sentence with “remind me” in it, or as it is when nothing is to be kept from being forgotten."""
    if first := _FIRST.match(text):
        phrase = text[first.end("call") : first.end()]
        return f"{first['call']}{_remind_me(phrase)}{text[first.end() :]}"
    if not (last := _LAST.match(text)):
        return text
    head = last["head"]
    for pattern, asked in _TO_DO:
        if found := pattern.match(head):
            act = _infinitive(found["act"]) if _BEHIND_IL_FAUT_QUE.search(head) else found["act"]
            return f"{found['call']}{asked}{act}"
    that = next((asked for speaks, asked in _THAT if speaks.search(head)), "remind me that ")
    return f"{that}{head}"


def _remind_me(phrase: str) -> str:
    if _ARABIC.search(phrase):
        return "فكرني"
    if re.search(r"oubli", phrase, re.IGNORECASE):
        return "rappelle-moi"
    return "remind me" if re.search(r"forget", phrase, re.IGNORECASE) else "fekkerni"


def _infinitive(act: str) -> str:
    """« (il faut que) j'appelle Youssef » → « appeler Youssef »."""
    verb, rest = re.match(r"(\w+)(.*)$", act, re.DOTALL).groups()  # type: ignore[union-attr]
    known = _INFINITIVES.get(verb.lower())
    return f"{known or (f'{verb}r' if verb.endswith('e') else verb)}{rest}"
