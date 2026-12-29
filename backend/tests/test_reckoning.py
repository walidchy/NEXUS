"""Sums and days: worked out by the rules, at once, and never guessed by a model."""

from datetime import date, datetime

import pytest

from nexus.application import reckoned as telling
from nexus.application.reckoned import reckoned
from nexus.domain.language import grammar as reading
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.numbers import counted_out
from nexus.domain.language.sums import sum_in, told
from nexus.domain.language.types import Language, Verb
from tests.desk import Desk
from tests.test_natural import CATALOGUE

# A Tuesday, ten past two in the afternoon.
NOW = datetime(2026, 12, 29, 14, 10).astimezone()


class _Today(date):
    @classmethod
    def today(cls) -> date:
        return NOW.date()


@pytest.fixture
def grammar(monkeypatch: pytest.MonkeyPatch) -> Grammar:
    monkeypatch.setattr(reading, "now", lambda: NOW)
    monkeypatch.setattr(telling, "date", _Today)
    return Grammar(CATALOGUE)


def answer(grammar: Grammar, said: str) -> str:
    found = grammar.read(said)
    assert [goal.verb for goal in found.goals] == [Verb.RECKON], found
    assert plain(grammar, found) and found.text == said
    return reckoned(found.goals[0], found.language)


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        # A model on the computer said 409.5 to this one.
        ("what's 17% of 2350 dirhams?", "17% of 2350 is 399.5."),
        ("Jarvis, what is 100 divided by 7?", "100 divided by 7 is about 14.29."),
        ("what's twelve times eight?", "12 times 8 is 96."),
        ("one hundred and twenty plus five", "120 plus 5 is 125."),
        ("1,250 + 3,000", "1250 plus 3000 is 4250."),
        ("12x8", "12 times 8 is 96."),
        ("(3+4)*5", "(3 plus 4) times 5 is 35."),
        ("what's 0.1 + 0.2", "0.1 plus 0.2 is 0.3."),
        ("add 20% to 350", "350 plus 20% is 420."),
        ("subtract 5 from 20", "20 minus 5 is 15."),
        ("what is half of 90", "half of 90 is 45."),
        ("square root of 144", "the square root of 144 is 12."),
        ("what's the average of 12, 15 and 18?", "the average of 12, 15, 18 is 15."),
        ("1234567 * 1000", "1,234,567 times 1000 is 1,234,567,000."),
        ("combien font 12 fois 8 ?", "12 fois 8, ça fait 96."),
        ("combien font douze fois huit ?", "12 fois 8, ça fait 96."),
        ("17 % de 2 350,50 €", "17 % de 2350,5, ça fait 399,585."),
        ("calcule 350 moins 20%", "350 moins 20 %, ça fait 280."),
        ("quelle est la moyenne de 12, 14 et 16,5 ?", "la moyenne de 12, 14, 16,5, ça fait environ 14,17."),
        ("ch7al hiya 17% d 2350", "17% d 2350 hiya 399.5."),
        ("شحال هي 12 في 8", "12 f 8 hiya 96."),
        ("شحال هي 17 فالمية من 2350", "17% d 2350 hiya 399.5."),
        ("شحال كتساوي 100 على 4", "100 3la 4 hiya 25."),
    ],
)
def test_a_sum_is_worked_out(grammar: Grammar, said: str, expected: str) -> None:
    assert answer(grammar, said) == expected


@pytest.mark.parametrize(
    "said",
    [
        *("12/5", "10/12/2026", "2-1", "17%", "12", "1/0", "call +212 6 12 34 56 78", "what's 100 euros in dirhams"),
        *("turn it up 20%", "remind me at 5 + 3", "open 3 tabs", "how much is 100 dirhams", "what is 5 star"),
        *("search for 2 times table", "add 5 and 6 to the list", "", "plus 10", "and of 3000?"),
    ],
)
def test_what_is_no_sum(said: str) -> None:
    assert sum_in(said) == ""


@pytest.mark.parametrize(
    ("said", "signs"),
    [
        ("and of 3000?", "17%*3000"),
        ("w dyal 3000?", "17%*3000"),
        ("et de 3000 ?", "17%*3000"),
        ("what about 3000?", "17%*3000"),
        ("and 20%?", "20%*2350"),
        ("plus 10", "399.5+10"),
        ("divided by 2", "399.5/2"),
        ("what's 5 + 5", "5+5"),
        ("thank you", ""),
    ],
)
def test_it_goes_on_with_the_last_one(said: str, signs: str) -> None:
    assert sum_in(said, before="17%*2350") == signs


def test_what_goes_on_for_ever_is_said_to_be_about_that() -> None:
    assert told("100/7+1/3", Language.ENGLISH).exact is False  # type: ignore[union-attr]
    assert told("1/8", Language.FRENCH) == ("1 divisé par 8", "0,125", True)
    assert told("1/3000", Language.ENGLISH).result == "0.000333"  # type: ignore[union-attr]
    assert told("2^9999", Language.ENGLISH) is None


def test_numbers_in_words() -> None:
    assert counted_out("two hundred and five plus quatre-vingt-dix") == "205 plus 90"
    assert counted_out("khamsa w 3echrin f tlata") == "25 f 3"


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("how many days until 14 March?", "75 days. It is on Sunday 14 March 2027."),
        # A model on the computer said 36.
        ("شحال من نهار باقي لعيد ميلادي؟ تزاديت نهار 14 مارس", "75 nhar. Ghadi tkoun nhar l-7edd 14 mars 2027."),
        ("how many days until my birthday? I was born on 14 March", "75 days. It is on Sunday 14 March 2027."),
        ("combien de jours avant vendredi ?", "3 jours. C'est le vendredi 1 janvier 2027."),
        ("how many days until tomorrow?", "1 day. It is on Wednesday 30 December 2026."),
        ("شحال باقي لراس العام؟", "3 nhar. Ghadi tkoun nhar j-jem3a 1 janvier 2027."),
        ("how many weeks until June 1st?", "22 weeks. It is on Tuesday 1 June 2027."),
        ("combien de semaines avant le 4 juin ?", "22 semaines et 3 jours. C'est le vendredi 4 juin 2027."),
        ("how many days since 5 March?", "299 days since Thursday 5 March 2026."),
        (
            "how many days between 3 March and 15 April?",
            "43 days between Wednesday 3 March 2027 and Thursday 15 April 2027.",
        ),
        ("what day is 14 May 2027?", "It is Friday 14 May 2027."),
        ("quel jour est le 14 mai 2027 ?", "C'est le vendredi 14 mai 2027."),
        ("how old am I? I was born on 14 May 2005", "21 years."),
    ],
)
def test_days_are_counted(grammar: Grammar, said: str, expected: str) -> None:
    assert answer(grammar, said) == expected


@pytest.mark.parametrize(
    "said",
    [
        *("how many days until the exam?", "how many days are left before the exam on 15 January?", "what day is it?"),
        *("how many days are in a week?", "what do I have on 14 March?", "remind me on 14 March to call Sara"),
    ],
)
def test_what_needs_more_than_a_calendar(grammar: Grammar, said: str) -> None:
    assert Verb.RECKON not in [goal.verb for goal in grammar.read(said).goals]


async def test_no_model_is_asked_and_the_next_question_goes_on(desk: Desk) -> None:
    assert (await desk.ask("what's 17% of 2350?"))[1] == "17% of 2350 is 399.5."
    assert (await desk.ask("and of 3000?", go_on=True))[1] == "17% of 3000 is 510."
    assert (await desk.ask("plus 10", go_on=True))[1] == "510 plus 10 is 520."
    assert desk.nexus.operator.meant("minus 20", desk.chat) == "an order"
    assert desk.model.asked == []
    desk.plays("What do you mean?")
    assert (await desk.ask("and of 3000?"))[1] == "What do you mean?", "a new conversation knows of no sum"
