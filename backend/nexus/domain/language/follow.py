"""What goes on with what was said a moment ago, without being an order or a question by itself.

“No, the other one.” “Not this one, the one by The Neighbourhood.” “Same thing, but in French.” Nobody who talks with NEXUS
says its name before that, and it was passed over as talk in the room: it seemed not to hear.
"""

import re

from nexus.domain.language.text import fold

# Words that point at one of several things, or at the same one.
_ONE = re.compile(
    r"\b(?:the |that |this |an?)?(?:other|another|same|first|second|third|last|next|previous|right|wrong)\b(?: (?:one|thing|song|tab|file))?"
    r"|\b(?:this|that|the \w+(?: \w+)?|which) one\b|\bthe one (?:by|of|from|with|about|in|on|i)\b|\bi (?:mean|meant|said)\b"
    r"|\b(?:l'|une? |la |le |les )(?:autres?|m[êe]mes?|deuxi[èe]me|premi[èe]re?|derni[èe]re?|suivante?|second[e]?)\b"
    r"|\bcel(?:ui|le)s?\b|\bje (?:veux dire|parle|disais)\b"
    r"|\b(?:khra|akhra|okhra|lakhra|lokhra|akhor|lakhor|lokhor|tanya|ttanya|lwla|lawla|nefs|bhalha|b7alha)\b"
    r"|\b(?:hadi|hada|hadik|hadak|hadok)\b|\b(?:li|lli) g[ou]lt\b"
    r"|(?<!\w)(?:ال|ل)?(?:أخرى|اخرى|آخر|اخر|خرى|خور|ثانية|تانية|أولى|اولى|لولة|نفس)(?!\w)"
    r"|(?<!\w)(?:هادي|هادا|هاديك|هاداك|هادوك|ديك|داك)(?!\w)|(?<!\w)(?:اللي|لي) (?:قلت|گلت)",
    re.IGNORECASE,
)
# These say by themselves that it was spoken about: “that reference from before”, « li glt lik », “the tab of the index form”.
_KNOWN = re.compile(
    r"\b(?:from before|(?:i|we) (?:said|mentioned|talked about)|i (?:mean|meant))\b|^\W*(?:the|that) (?:tab|page|song|video|file|folder"
    r"|window) (?:of|about|with|from|by|called)\b|^\W*l[ae'] ?(?:onglet|page|chanson|vid[ée]o|fichier|dossier) (?:de|du|sur|avec)\b"
    r"|\b(?:que j'ai|dont j'ai) (?:dit|parl[ée])\b|\b(?:li|lli) g[ou]?lt\b|(?<!\w)(?:اللي|لي) (?:قلت|گلت|هضرنا|دوينا)"
    r"|, (?:not|pas|machi) (?:in |on |f |sur |dans |the |l[ae'] ?)?\w+\W*$|، ?ماشي \w+\W*$|^\W*(?:لا|la) ?،? (?:ف|f )\w+\W*$",
    re.IGNORECASE,
)
# How somebody begins who puts something right, and the “but” or “instead” of whoever changes it.
_PUTS_RIGHT = re.compile(
    r"^\W*(?:no|nope|not|non|pas|la|lla|machi|mashi|again|same|but|and|instead|rather|actually|et|mais|encore|w|walakin|"
    r"لا|لاء|ماشي|و|ولكن|عاوتاني|نفس)(?!\w)"
    r"|\b(?:but|not|instead|mais|pas|plut[ôo]t|walakin|machi)\b|(?<!\w)(?:ولكن|ماشي)(?!\w)",
    re.IGNORECASE,
)
# One word that is also a curse.
_ALONE = frozenset({"khra", "خرى", "خرا"})
# A short sentence. Whoever tells somebody in the room about “the other one” says more.
_WORDS = 14
# Somebody talks about what they or others did or think, and not about what NEXUS is to do.
_TELLS = re.compile(
    r"\b(?:i|he|she|we|they|you) (?:think|thought|know|knew|went|was|were|saw|told|like|liked|love|hate|had|don't|didn't|am|are|is)\b"
    r"|\b(?:was|were|is so|are so|same here)\b"
    r"|\b(?:je|il|elle|on|nous|ils) (?:pense|crois|sais|suis|est|étais|était|ai|a|avons|ont|aime)\b",
    re.IGNORECASE,
)


def goes_on(text: str) -> bool:
    """Whether this only makes sense to somebody who heard what came before."""
    words = text.split()
    if not words or len(words) > _WORDS or _TELLS.search(text):
        return False
    points = _ONE.search(text)
    if _KNOWN.search(text) or (points and re.search(r"^\W*(?:again|encore|عاوتاني)\b", text, re.IGNORECASE)):
        return True
    return bool(
        points
        and (len(words) > 1 or fold(text) not in _ALONE)
        and (_PUTS_RIGHT.search(text) or points.end() - points.start() >= len(text.strip(" .!?؟")) - 12)
    )
