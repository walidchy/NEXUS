"""Which numbers a small model may give, because they follow from what it has read."""

import pytest

from nexus.application.sums import added_up, how_long, made_up

BUDGET = "item,amount\nrent,3200\nfood,1400\ntransport,350\ninternet,299\n"
SALES = "month,sold,returned\nJune,7310,12\nJuly,9155,30\nAugust,3980,4\n"
INVOICES = [f"Invoice {n}\nItems: 3\nTotal: {total} MAD\n" for n, total in enumerate((320, 475, 590), 1)]


@pytest.mark.parametrize(
    ("asked", "answer", "read", "wrong"),
    [
        # A column, and one number from each file.
        ("add up the amounts in budget.csv", "It comes to 5249.", [BUDGET], []),
        ("add up the amounts in budget.csv", "It comes to 5349.", [BUDGET], ["5349"]),
        ("add up the three invoices", "1385 MAD", INVOICES, []),
        ("add up the three invoices", "1,385.00 MAD", INVOICES, []),
        ("add up the three invoices", "1485 MAD", INVOICES, ["1485"]),
        ("jme3 liya les factures", "1485 MAD", INVOICES, ["1485"]),
        # Nobody asked for a sum, and the answer says that it is one.
        ("summarise budget.csv", "Rent is 3200. The total is 5 349.", [BUDGET], ["5 349"]),
        ("résume budget.csv", "Le loyer est de 3200, le total de 5 249.", [BUDGET], []),
        ("what is in budget.csv?", "Four lines, among them 777.", [BUDGET], []),
        # What lies between two, an average, a share.
        ("how much more did July sell than August?", "5175 more", [SALES], []),
        ("how much more did July sell than August?", "5275 more", [SALES], ["5275"]),
        ("what is the average of what was sold?", "About 6815.", [SALES], []),
        ("what is the average of what was sold?", "About 6825.", [SALES], ["6825"]),
        ("what do rent and food cost altogether?", "4600", [BUDGET], []),
        ("what is 20% of the rent?", "640", [BUDGET], []),
        ("what is 20% of the rent?", "650", [BUDGET], ["650"]),
        # What was read, also rounded, and what is too small to be a sum.
        ("what is the total?", "about 1121 dh", ["Total: 1 120,50 dh"], []),
        ("what is the total?", "1120.5 dh, on 2 lines", ["Total: 1 120,50 dh"], []),
        ("what is the total of files?", "3 files in all", ["a.txt b.txt c.txt"], []),
    ],
)
def test_which_numbers_cannot_be_true(asked: str, answer: str, read: list[str], wrong: list[str]) -> None:
    assert made_up(asked, answer, [asked], read) == wrong


def test_what_was_said_before_in_the_conversation_is_known() -> None:
    assert made_up("write that total to a file", "1385", ["The total is 1385 MAD."], ["ready"]) == []


def test_a_long_table_is_looked_at_in_a_moment() -> None:
    table = "\n".join(f"line {n},{n * 37 % 991}" for n in range(3000))
    assert made_up("add up the amounts", "123456789", [], [table]) == ["123456789"]


def _files(*texts: str) -> dict[str, str]:
    return {f"/home/sara/Documents/{n}.txt": text for n, text in enumerate(texts, 1)}


TAXED = "Net: 300 MAD\nVAT 20 %: 60 MAD\nTotal to pay: 360 MAD, due by 2026-03-01\nThank you, 0522-334455\n"


@pytest.mark.parametrize(
    ("texts", "added"),
    [
        (_files(BUDGET), "amount adds up to 5249, on average 1312.25"),
        (_files(SALES), "sold adds up to 20445, on average 6815; returned adds up to 46, on average 15.33"),
        (_files("quoi;prix\npain;4,50\nlait;12,00 dh\nthé;1 120,25\n"), "prix adds up to 1136.75, on average 378.92"),
        (_files(BUDGET, "just words"), "in 1.txt, amount adds up to 5249, on average 1312.25"),
        (_files(*INVOICES), "320 + 475 + 590 = 1385"),
        # The tax, a date and a telephone number stand beside the amount.
        (_files(TAXED, "Total: 75.5 MAD\nPaid on 2026-04-01"), "360 + 75.5 = 435.5"),
        # Not in every line a number, no table, one that names no amount, and a table of names.
        (_files("item,amount\nrent,3200\nfood,about 1400\ntransport,350\n"), ""),
        (_files("The rent is 3200 and the food 1400."), ""),
        (_files(*INVOICES, "Call the dentist on Monday at 10."), ""),
        (_files("name,town\nSara,Rabat\nAli,Fes\n"), ""),
        ({}, ""),
    ],
)
def test_what_is_added_up(texts: dict[str, str], added: str) -> None:
    line = f"(NEXUS has added this up: {added}.)" if added else ""
    assert added_up("what does it come to in all?", texts) == line
    for asked in ("what is in there?", "how much more is the first than the second?", "what is 20% of the first?"):
        assert added_up(asked, texts) == ""


@pytest.mark.parametrize(
    "asked",
    [
        "add up my bills",
        "how much did I spend?",
        "combien j'ai dépensé en tout ?",
        "jme3 liya chhal khserto",
        "ch7al khsert?",
    ],
)
def test_what_asks_for_a_sum(asked: str) -> None:
    assert added_up(asked, _files(BUDGET))


@pytest.mark.parametrize(
    "asked",
    [
        "how many words does my essay have?",
        "combien de mots dans mon texte ?",
        "ch7al dyal lkelmat? ch7al mn kelma fih?",
        "word count of a.txt",
    ],
)
def test_words_are_counted_when_somebody_asks(asked: str) -> None:
    assert how_long(asked, _files("one two\nthree\n")) == "(NEXUS has counted: 1.txt has 2 lines and 3 words.)"
    assert how_long("what does my essay say?", _files("one two\nthree\n")) == ""
