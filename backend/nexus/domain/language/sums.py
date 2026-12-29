"""A sum that somebody asks for: “what's 17% of 2350?”, « combien font 12 fois 8 ? », « شحال هي 12 في 8 ».

A model of two billion numbers said 409.5 to the first of these. It is 399.5, and there is nothing to think about: the
sentence is turned into signs, `17%*2350`, and worked out in whole numbers and fractions. A sentence that holds anything
else than a sum is left alone.
"""

import re
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isqrt
from typing import NamedTuple

from nexus.domain.language.numbers import counted_out
from nexus.domain.language.text import fold, keys
from nexus.domain.language.types import Language

_LONGEST = 160


def _phrases(table: dict[str, str]) -> dict[tuple[str, ...], str]:
    """Each way to say it, the longest first."""
    listed = [(tuple(way.split()), sign) for sign, ways in table.items() for way in ways.split("|")]
    return dict(sorted(listed, key=lambda one: -len(one[0])))


# What the words between two numbers mean. `f` and `3la` are how Darija multiplies and divides.
_SIGNS = _phrases(
    {
        "+": "plus|zaid|zad|zayed|za2id",
        "-": "minus|less|moins|na9s|na9is|na9es",
        "*": "times|x|multiplied by|fois|multiplie par|f|fi|mdroba f|mdrob f|mdroub f|madroub f|madrouba f",
        "/": "divided by|over|divise par|sur|3la|m9soma 3la|m9soum 3la|m9souma 3la|m9som 3la",
        "%": "percent|per cent|pour cent|pourcent|f lmya|f mya|fl mya|flmya|flmia|b mya|b lmya",
        "^": "to the power of|to the power|puissance|exposant",
        "^2": "squared|au carre",
        "^3": "cubed|au cube",
    }
)
# What stands before a number and has a “of” in it.
_AHEAD = _phrases(
    {
        "sqrt": "the square root of|square root of|la racine carree de|racine carree de|la racine de|racine de|jdr dyal|jdr d",
        "avg": "the average of|average of|the mean of|la moyenne de|moyenne de|moyenne|lmoyenne d|lmoyenne dyal|m3dl dyal|m3dl d"
        "|lmo3adal d|mo3adal d",
        "sum": "the sum of|sum of|la somme de|somme de|mjmo3 dyal|lmajmou3 d|majmou3 d",
        "half": "a half of|half of|half|la moitie de|moitie de|ness dyal|ness d|noss d|nos d",
        "third": "a third of|le tiers de|tiers de|tolot d",
        "quarter": "a quarter of|quarter of|le quart de|quart de|rbe3 d|rob3 d",
        "double": "the double of|double of|double|twice|le double de|double de",
    }
)
# “Add 5 to 20”, « soustrais 5 de 20 », `9sem 20 3la 4`: the verb says what is done, and a small word parts the two.
_VERBS = {
    **dict.fromkeys(("add", "ajoute", "additionne", "jme3"), "+"),
    **dict.fromkeys(("subtract", "soustrais", "enleve", "n9es", "na9es"), "-"),
    **dict.fromkeys(("multiply", "multiplie", "dreb"), "*"),
    **dict.fromkeys(("divide", "divise", "9sem", "9ssem"), "/"),
}
_BETWEEN = frozenset(keys("and to by from with et a de par avec w ou 3la mn men f"))
_AND = frozenset(keys("and et w ou o , ;"))
_OF = frozenset(keys("of de d dyal mn men from du sur"))
_MONEY = frozenset(
    keys("dirhams dirham dh dhs mad drhm drahm drahem ryal euros euro eur dollars dollar usd kg kilos km euros")
)
# What may stand around it. Anything else means that more is wanted than a sum.
_AROUND = frozenset(
    keys(
        "what what's whats s is are how much many does do make makes calculate compute work out can could you tell me the result"
        " answer to of please pls jarvis nexus hey ok okay equal equals so and then now"
        " about if combien font fait ca c'est c est calcule calcule-moi calculer peux-tu tu peux dis-moi quel quelle resultat le la de"
        " egal egale egalent donne donnent moi svp stp et alors maintenant"
        " ch7al chhal hi hiya howa huwa katsawi kaysawi ktsawi ysawi tsawi kat3ti kay3ti kt3ti 7seb 7sb a7sb 7sebli liya lia"
        " chno chnou achno 3tini natija dyal km kam 3afak w daba goul"
    )
)
_ASKS = frozenset(
    keys("what what's whats how much calculate compute combien calcule calculer ch7al chhal 7seb 7sb a7sb kam km")
)
_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*"
# `3la` and `7seb` are words, and begin with a figure.
_TOKENS = re.compile(
    rf"(?P<word>(?:\d(?=[^\W\d_]{{2}}))?[^\W\d_]\w*(?:['’-][^\W\d_]\w*)*)|(?P<number>{_NUMBER})|(?P<sign>[-+*/^()%×÷−,;])"
    r"|(?P<other>\S)"
)
# “12x8” and “50dh”: a figure and a word that are written in one.
_TIED = re.compile(r"(?i)(?<=\d)(?=(?:x\s*\d|(?:dhs?|mad|eur|euros?|usd|dollars?|kg|km)\b))")
_A_DATE_OR_A_SCORE = re.compile(r"\W*(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{1,4}-\d{1,4}(?:-\d{1,4})?)\W*")
_WRITTEN = {"×": "*", "÷": "/", "−": "-"}
_PERCENT_OF = re.compile(r"([\d.]+%)\*([\d.]+)")


class Told(NamedTuple):
    asked: str
    result: str
    # Whether that is all of it, or the first figures of something that goes on.
    exact: bool


def sum_in(text: str, language: Language = Language.ENGLISH, before: str = "") -> str:
    """The sum a sentence asks for, in signs, or nothing when it asks for something else. With `before`, the one that was
    worked out just now, “and of 3000?” and “plus 10” go on with it."""
    if len(text) > _LONGEST or _A_DATE_OR_A_SCORE.fullmatch(text):
        return ""
    said = _cut(counted_out(text), language)
    if not any(kind == "number" for kind, _ in said):
        return ""
    signs = _as_an_order(said) or _in_signs(said, before)
    if not signs or _value(signs) is None:
        return ""
    # “12 x 8” is a sum by itself. A number alone is none, whatever is asked about it.
    return signs if re.search(r"[-+*/^]|[a-z]\(", signs.lstrip("-")) else ""


def _cut(text: str, language: Language) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for match in _TOKENS.finditer(re.sub(r"(?i)\bx(?=\d)", "x ", _TIED.sub(" ", text))):
        kind = str(match.lastgroup)
        if kind == "number":
            found.append((kind, _plain_number(match[0], language)))
        elif kind == "sign":
            found.append((kind, _WRITTEN.get(match[0], match[0])))
        elif kind == "word":
            found += [("word", key) for key in keys(match[0]) or (fold(match[0]),)]
        elif match[0] not in "?!.=؟،€$£\"'“”«»:":
            found.append(("other", match[0]))
        elif match[0] == "،":
            found.append(("sign", ","))
    return found


def _plain_number(said: str, language: Language) -> str:
    """`2 350,50` and `2,350.50` → `2350.50`. A comma before three figures is a thousand in English, and part of one in
    French."""
    said = re.sub(r"[ \u00a0\u202f]", "", said)
    comma, dot = said.rfind(","), said.rfind(".")
    if comma >= 0 and dot >= 0:
        thousands = "," if dot > comma else "."
        return said.replace(thousands, "").replace(",", ".")
    if said.count(",") > 1 or said.count(".") > 1:
        return said.replace(",", "").replace(".", "")
    if comma >= 0 and language is Language.ENGLISH and re.fullmatch(r"\d{1,3},\d{3}", said):
        return said.replace(",", "")
    return said.replace(",", ".")


def _as_an_order(said: list[tuple[str, str]]) -> str:
    """“Add 20% to 350” → `350+20%`."""
    at = next((at for at, (kind, word) in enumerate(said) if kind != "word" or word not in _AROUND), len(said))
    if at >= len(said) or (sign := _VERBS.get(said[at][1])) is None:
        return ""
    left, right, behind = "", "", False
    for kind, word in said[at + 1 :]:
        if kind == "number" or (kind == "sign" and word == "%"):
            if behind:
                right += word
            else:
                left += word
        elif left and not behind and ((kind == "word" and word in _BETWEEN) or word == ","):
            behind = True
        elif kind != "word" or word not in _MONEY | _AROUND:
            return ""
    if not (left and right):
        return ""
    # What is added “to” something, or taken “from” it, is named first.
    turned = sign == "-" or (sign == "+" and left.endswith("%"))
    return f"{right}{sign}{left}" if turned else f"{left}{sign}{right}"


def _in_signs(said: list[tuple[str, str]], before: str) -> str:
    signs: list[str] = []
    many = ""  # “the average of 12, 15 and 18”
    index = 0
    goes_on = False
    while index < len(said):
        kind, word = said[index]
        last = signs[-1] if signs else ""
        ends_a_number = bool(last) and (last[-1].isdigit() or last[-1] in "%)")
        if kind == "number":
            if ends_a_number:
                if not many:
                    return ""  # a telephone number
                signs.append(",")
            signs.append(word)
        elif kind == "sign" and word in ",;" and not signs:
            pass  # “Jarvis, …”
        elif kind == "sign" and word in ",;":
            if not many:
                return ""
            signs.append(",")
        elif kind == "sign":
            signs.append(word)
        elif kind == "other":
            return ""
        elif not ends_a_number and (found := _said_at(said, index, _AHEAD)):
            sign, size = found
            many = sign if sign in {"avg", "sum"} else many
            signs.append(f"{sign}(")
            index += size
            continue
        elif (ends_a_number or not signs) and (found := _said_at(said, index, _SIGNS)):
            sign, size = found
            goes_on = goes_on or not signs
            signs.append(sign)
            index += size
            continue
        elif many and ends_a_number and word in _AND:
            signs.append(",")
        elif last.endswith("%") and word in _OF:
            signs.append("*")
        elif not signs and before and word in _OF:
            # “And of 3000?” after “17% of 2350”.
            goes_on = True
        elif (ends_a_number and word in _MONEY) or (
            word in _AROUND and (not signs or not any(kind == "number" for kind, _ in said[index:]))
        ):
            pass
        else:
            return ""
        index += 1
    written = "".join(signs).replace(",,", ",")
    written += ")" * (written.count("(") - written.count(")"))
    asks = any(kind == "word" and word in _ASKS for kind, word in said)
    return _going_on(written, before, goes_on or not asks) if before else written


def _going_on(signs: str, before: str, goes_on: bool) -> str:
    """`+10`, `3000` and `20%` after `17%*2350`."""
    if signs[:1] and signs[0] in "+-*/^" and goes_on:
        value = _value(before)
        return f"{_decimal(value)}{signs}" if value is not None and _is_short(value) else f"({before}){signs}"
    if match := _PERCENT_OF.fullmatch(before):
        if re.fullmatch(r"[\d.]+", signs):
            return f"{match[1]}*{signs}"
        if re.fullmatch(r"[\d.]+%", signs):
            return f"{signs}*{match[2]}"
    return signs


def _said_at(said: list[tuple[str, str]], index: int, table: dict[tuple[str, ...], str]) -> tuple[str, int] | None:
    for way, sign in table.items():
        if len(said) >= index + len(way) and all(said[index + at] == ("word", word) for at, word in enumerate(way)):
            return sign, len(way)
    return None


# -- working it out ---------------------------------------------------------------------------------

_PIECES = re.compile(r"\d+(?:\.\d+)?|[a-z]+\(|[-+*/^()%,]")
_PARTS = {"half(": Fraction(1, 2), "third(": Fraction(1, 3), "quarter(": Fraction(1, 4), "double(": Fraction(2)}


class _Wrong(Exception):
    """These signs are no sum."""


def _value(signs: str) -> Fraction | None:
    pieces = _PIECES.findall(signs)
    if "".join(pieces) != signs or not pieces:
        return None
    reader = _Reader(pieces)
    try:
        value, _ = reader.added()
        return value if reader.at == len(pieces) else None
    except (_Wrong, ZeroDivisionError, OverflowError):
        return None


class _Reader:
    def __init__(self, pieces: list[str]) -> None:
        self.pieces, self.at = pieces, 0

    def next(self) -> str:
        return self.pieces[self.at] if self.at < len(self.pieces) else ""

    def take(self) -> str:
        piece = self.next()
        self.at += 1
        return piece

    def added(self) -> tuple[Fraction, bool]:
        value, share = self.multiplied()
        while self.next() in {"+", "-"}:
            sign = 1 if self.take() == "+" else -1
            more, is_share = self.multiplied()
            # “350 plus 20%” is 20% of the 350.
            value += sign * (value * more if is_share and not share else more)
        return value, share

    def multiplied(self) -> tuple[Fraction, bool]:
        value, share = self.raised()
        while self.next() in {"*", "/"}:
            times = self.take() == "*"
            by, _ = self.raised()
            value, share = (value * by if times else value / by), False
        return value, share

    def raised(self) -> tuple[Fraction, bool]:
        value, share = self.single()
        while self.next() == "^":
            self.take()
            power, _ = self.single()
            if power.denominator != 1 or abs(power) > 64:
                raise _Wrong
            value = value ** int(power)
        return value, share

    def single(self) -> tuple[Fraction, bool]:
        piece = self.take()
        if piece == "-":
            value, share = self.raised()
            return -value, share
        if piece == "(":
            value, _ = self.added()
            self._closed()
        elif piece in {"avg(", "sum("}:
            found = [self.added()[0]]
            while self.next() == ",":
                self.take()
                found.append(self.added()[0])
            self._closed()
            value = sum(found, Fraction(0)) / (len(found) if piece == "avg(" else 1)
        elif piece == "sqrt(":
            value = _root(self.added()[0])
            self._closed()
        elif piece in _PARTS:
            value = self.added()[0] * _PARTS[piece]
            self._closed()
        elif piece[:1].isdigit():
            if len(piece) > 18:
                raise _Wrong
            value = Fraction(piece)
        else:
            raise _Wrong
        if self.next() == "%":
            self.take()
            return value / 100, True
        return value, False

    def _closed(self) -> None:
        if self.take() != ")":
            raise _Wrong


def _root(value: Fraction) -> Fraction:
    if value < 0:
        raise _Wrong
    above, below = isqrt(value.numerator), isqrt(value.denominator)
    if above * above == value.numerator and below * below == value.denominator:
        return Fraction(above, below)
    with localcontext() as context:
        context.prec = 24
        return Fraction((Decimal(value.numerator) / Decimal(value.denominator)).sqrt())


# -- telling it --------------------------------------------------------------------------------------

_WORDS: dict[Language, dict[str, str]] = {
    Language.ENGLISH: {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "%*": "of"},
    Language.FRENCH: {"+": "plus", "-": "moins", "*": "fois", "/": "divisé par", "%*": "de"},
    Language.DARIJA: {"+": "zaid", "-": "na9is", "*": "f", "/": "3la", "%*": "d"},
}
_MANY = {
    "avg(": ("the average of", "la moyenne de", "l-moyenne dyal"),
    "sum(": ("the sum of", "la somme de", "l-majmou3 dyal"),
    "sqrt(": ("the square root of", "la racine carrée de", "l-jidr dyal"),
    "half(": ("half of", "la moitié de", "ness dyal"),
    "third(": ("a third of", "le tiers de", "tolot dyal"),
    "quarter(": ("a quarter of", "le quart de", "rbe3 dyal"),
    "double(": ("twice", "le double de", "jouj merrat"),
}
_ORDER = (Language.ENGLISH, Language.FRENCH, Language.DARIJA)


def told(signs: str, language: Language) -> Told | None:
    """`17%*2350` → “17% of 2350” and “399.5”."""
    value = _value(signs)
    if value is None:
        return None
    exact = _is_short(value)
    return Told(_in_words(signs, language), _shown(value, language), exact)


def _in_words(signs: str, language: Language) -> str:
    words, pieces = _WORDS[language], _PIECES.findall(signs)
    said: list[str] = []
    opened: list[bool] = []  # whether each open bracket is one of a sum of many
    for at, piece in enumerate(pieces):
        before = pieces[at - 1] if at else ""
        if piece in _MANY:
            said.append(f"{_MANY[piece][_ORDER.index(language)]} ")
            opened.append(True)
        elif piece == "(":
            said.append("(")
            opened.append(False)
        elif piece == ")":
            said.append("" if opened and opened.pop() else ")")
        elif piece == ",":
            said.append(", ")
        elif piece == "%":
            said.append(" %" if language is Language.FRENCH else "%")
        elif piece == "*" and before == "%":
            said.append(f" {words['%*']} ")
        elif piece == "-" and (not before or before in {"(", "*", "/", "+", "-", "^", ","}):
            said.append("-")
        elif piece in words:
            said.append(f" {words[piece]} ")
        else:
            said.append(_shown(Fraction(piece), language) if piece[:1].isdigit() else piece)
    return "".join(said).strip()


def _is_short(value: Fraction) -> bool:
    """Whether it can be written down whole, in a few figures."""
    rest = value.denominator
    for prime in (2, 5):
        while rest % prime == 0:
            rest //= prime
    return rest == 1 and len(_decimal(value).partition(".")[2]) <= 6


def _decimal(value: Fraction) -> str:
    with localcontext() as context:
        context.prec = 40
        written = f"{Decimal(value.numerator) / Decimal(value.denominator):f}"
    return written.rstrip("0").rstrip(".") if "." in written else written


def _shown(value: Fraction, language: Language) -> str:
    written = _decimal(value)
    if not _is_short(value):
        # Two figures behind the point, or the first three that are not nothing.
        whole = abs(value) >= 1
        with localcontext() as context:
            context.prec = 40
            number = Decimal(value.numerator) / Decimal(value.denominator)
            written = f"{number:.2f}" if whole else f"{number:.3g}"
        written = f"{Decimal(written):f}"
        written = written.rstrip("0").rstrip(".") if "." in written else written
    whole_part, point, behind = written.partition(".")
    if len(whole_part.lstrip("-")) > 4:
        apart = "," if language is Language.ENGLISH else "\u00a0"
        whole_part = f"{int(whole_part):,}".replace(",", apart)
    return whole_part + (("," if language is Language.FRENCH else ".") + behind if point else "")
