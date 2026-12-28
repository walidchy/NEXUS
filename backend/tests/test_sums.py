"""Which numbers a small model may give, because they follow from what it has read."""

import pytest

from nexus.application.sums import added_up, made_up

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


@pytest.mark.parametrize(
    ("texts", "added"),
    [
        ([BUDGET], "amount adds up to 5249"),
        ([SALES], "sold adds up to 20445; returned adds up to 46"),
        (["quoi;prix\npain;4,50\nlait;12,00 dh\nthé;1 120,25\n"], "prix adds up to 1136.75"),
        (INVOICES, "320 + 475 + 590 = 1385"),
        (["Total: 320 MAD\nPaid on 2026-03-01", "Total: 75.5 MAD\nPaid on 2026-04-01"], "320 + 75.5 = 395.5"),
        # Not in every line a number, no table, one that has nothing, and a table of names.
        (["item,amount\nrent,3200\nfood,about 1400\ntransport,350\n"], ""),
        (["The rent is 3200 and the food 1400."], ""),
        ([*INVOICES, "nothing here"], ""),
        (["name,town\nSara,Rabat\nAli,Fes\n"], ""),
    ],
)
def test_what_is_added_up(texts: list[str], added: str) -> None:
    line = f"(NEXUS has added this up: {added}.)" if added else ""
    assert added_up("what does it come to in all?", texts) == line
    assert added_up("what is in there?", texts) == ""
