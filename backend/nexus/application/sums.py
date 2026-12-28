"""Sums for a small model: worked out here where that is plain, and doubted where it gives one that cannot be true.

Asked for the sum of three invoices, a real model added them up in its head and wrote 1485 into a file, as surely as it
writes everything else. They come to 1385. So the columns of a table and the totals of several files are added up for it
when a sum is asked for. A number that stands in what it read, or that is a sum, a difference or an average of it, is left
alone. Any other one it has to work out with a script.
"""

import re
from itertools import product
from math import ceil, floor, prod
from pathlib import Path

# What has to be worked out, and what an answer calls a number that was.
_WORKED_OUT = re.compile(
    r"\b(?:totals?|sum|altogether|in all|average|somme|totale?s?|totaux|en tout|moyenne|lmejmou3|mejmou3|majmou3)\b",
    re.I,
)
_TO_WORK_OUT = re.compile(
    rf"{_WORKED_OUT.pattern}|\badd (?:up|together)\b|\bhow much (?:more|less)\b|\bpercent|%|\bdifference\b"
    r"|\badditionne|\bcombien de (?:plus|moins)\b|\bpourcent|\bdifférence\b|\bjme3\b",
    re.I,
)
_PERCENT = re.compile(r"%|\bpercent|\bpourcent", re.I)
_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\w)|\d+(?:[.,]\d+)*")
_ONLY_A_NUMBER = re.compile(r"[^\d\w]{0,2}\d[\d.,\u00a0\u202f ]*(?: ?(?:dh|dhs|mad|eur|usd|€|\$|%))?", re.I)
_WITH_A_COMMA = re.compile(r"(\d+),(\d{1,2})(?!\d)")
# How many ways of taking one number from each file are tried, and how many numbers are held against each other.
_WAYS, _MANY = 5000, 400


# A request for a sum, and not for what lies between two numbers.
_TO_ADD_UP = re.compile(
    rf"{_WORKED_OUT.pattern}|\badd (?:up|together)\b|\badditionne|\bjme3\b|\bhow much did\b|\bcombien (?:ai-je|j'ai)\b"
    r"|\bch[7h]al (?:khsert|serft|khlles)",
    re.I,
)
_HOW_LONG = re.compile(
    r"\bhow many (?:lines|words|rows)\b|\bword count\b|\bcombien de (?:lignes|mots)\b|\bnombre de (?:lignes|mots)\b"
    r"|\bch[7h]al (?:mn |dyal |d )?(?:ster|star|stour|lignes?|kelma|kelmat|mots?)\b",
    re.I,
)
# The line of a bill that says how much it is, and what stands beside it without being an amount.
_AMOUNT = re.compile(r"\b(?:total|to pay|amount|due|net|montant|à payer|somme)\b", re.I)
_DATE = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b|\d+ ?%")


def added_up(asked: str, texts: dict[str, str]) -> str:
    """What the files that were read come to, in a line for the model. Nothing when no sum was asked for.

    Of a table its columns. Of several bills, letters or notes the amount that each of them names, if every one does.
    A sum that is given has to be right, so in any other case there is none.
    """
    if not _TO_ADD_UP.search(asked) or not texts:
        return ""
    tables = {name: columns for name, text in texts.items() if (columns := _columns(text))}
    if tables:
        where = "in {}, " if len(texts) > 1 else ""
        found = [
            f"{where.format(Path(name).name)}{column} adds up to {_said(sum(numbers))}, on average {_said(sum(numbers) / len(numbers))}"
            for name, columns in tables.items()
            for column, numbers in columns
        ]
        return f"(NEXUS has added this up: {'; '.join(found[:6])}.)"
    amounts = [_amount(text) for text in texts.values()]
    known = [amount for amount in amounts if amount is not None]
    if len(known) < 2 or len(known) != len(amounts):
        return ""
    return f"(NEXUS has added this up: {' + '.join(map(_said, known))} = {_said(sum(known))}.)"


def asks_how_long(asked: str) -> bool:
    """Whether somebody wants to know how many lines or words a file has."""
    return bool(_HOW_LONG.search(asked))


def how_long(asked: str, texts: dict[str, str]) -> str:
    """How many lines and words the files have that were read whole, when that is what was asked."""
    if not asks_how_long(asked) or not texts:
        return ""
    counts = [
        f"{Path(name).name} has {len(text.splitlines())} lines and {len(text.split())} words"
        for name, text in texts.items()
    ]
    return f"(NEXUS has counted: {'; '.join(counts[:6])}.)"


def _columns(text: str) -> list[tuple[str, list[float]]]:
    """The columns of a table with a line of names on top, as far as every line has a number in them."""
    lines = [line for line in text.splitlines() if line.strip()]
    sign = next((sign for sign in ("\t", ";", ",") if lines and sign in lines[0]), "")
    rows = [line.split(sign) for line in lines] if sign else []
    if len(rows) < 3 or len({len(row) for row in rows}) != 1:
        return []
    found = []
    for name, *cells in zip(*rows, strict=True):
        numbers = [
            next(iter(_numbers(cell).values()), None) for cell in cells if _ONLY_A_NUMBER.fullmatch(cell.strip())
        ]
        if len(numbers) == len(cells) and not _ONLY_A_NUMBER.fullmatch(name.strip()):
            found.append((name.strip(), [number for number in numbers if number is not None]))
    return found


def _amount(text: str) -> float | None:
    """What a bill comes to: the largest number that ends a line about an amount. The tax and the parts are smaller."""
    ends = [
        list(numbers.values())[-1]
        for line in text.splitlines()
        if _AMOUNT.search(line) and (numbers := _numbers(_DATE.sub(" ", line)))
    ]
    return max(ends, default=None)


def _said(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def made_up(asked: str, text: str, given: list[str], read: list[str]) -> list[str]:
    """The numbers of a sum, a difference or an average that do not follow from what was read.

    `given` is what the model was told besides: the request and the conversation before it.
    """
    if not (_TO_WORK_OUT.search(asked) or _WORKED_OUT.search(text)):
        return []
    known = {value for one in [*given, *read] for value in _every_number(one)}
    own = {said: value for said, value in _numbers(text).items() if value >= 10 or value % 1}
    own = {said: value for said, value in own.items() if not _is_about(value, known)}
    if not own:
        return []
    follows = _what_follows(
        read, percent=bool(_PERCENT.search(asked)), asked=known if _PERCENT.search(asked) else set()
    )
    return [said for said, value in own.items() if not _is_about(value, follows)]


def _is_about(value: float, known: set[float]) -> bool:
    """`1120.5` may be given as it is, as 1120 and as 1121."""
    return any(
        value in {one, floor(one), ceil(one), round(one, 1), round(one, 2)} for one in known if abs(one - value) < 1
    )


def _what_follows(read: list[str], percent: bool, asked: set[float]) -> set[float]:
    """The sums and averages of the columns that were read, of one number from each text, and what lies between two."""
    follows: set[float] = set()
    for text in read:
        rows = [row for line in text.splitlines() if (row := list(_numbers(line).values()))]
        columns = [[row[at] for row in rows if len(row) > at] for at in range(max(map(len, rows), default=0))]
        columns += [
            [row[-1] for row in rows],
            [value for row in rows for value in row],
            [value for row in rows for value in row if value >= 10],
        ]
        for column in filter(None, columns):
            follows |= {sum(column), sum(column) / len(column)}
    choices = [sorted(_every_number(text)) for text in read]
    choices = [choice for choice in choices if choice]
    if len(choices) > 1 and prod(map(len, choices)) <= _WAYS:
        for way in product(*choices):
            follows |= {sum(way), sum(way) / len(way)}
    every = sorted({value for choice in choices for value in choice})[:_MANY]
    follows |= {b - a for a in every for b in every if b > a} | {a + b for a in every for b in every}
    if percent:
        follows |= {a * p / 100 for a in every for p in asked if p <= 100} | {
            100 * a / b for a in every for b in every if b
        }
    return follows


def _numbers(text: str) -> dict[str, float]:
    """`5249`, `5,249.0` and `5 249` are one number. The last sign is a decimal one unless three digits follow it."""
    found = {}
    for said in _NUMBER.findall(text):
        head, sign, tail = said.rpartition("." if said.rfind(".") > said.rfind(",") else ",")
        decimal = sign and (len(tail) != 3 or not head.strip("0"))
        digits = re.sub(r"\D", "", head if decimal else said)
        found[said] = float(f"{digits or 0}.{tail if decimal else 0}")
    return found


def _every_number(text: str) -> set[float]:
    """All that the digits of a text may stand for: `9155,3980` in a table is two numbers, and one in a letter."""
    parts = re.findall(r"\d+", text) + re.findall(r"\d+\.\d+", text)
    return {*_numbers(text).values(), *map(float, parts), *(float(f"{a}.{b}") for a, b in _WITH_A_COMMA.findall(text))}


def work_it_out(numbers: list[str]) -> str:
    """What the model is told. The first line is the reason, and is the same for every number."""
    return (
        f"That sum is wrong.\n{' and '.join(numbers[:3])} does not follow from what you have read. Call code_run now, with "
        "a short script that works it out from those numbers and prints the result. Then go on with my request."
    )
