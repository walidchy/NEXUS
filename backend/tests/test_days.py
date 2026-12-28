"""How many days it is until a date: counted, in the three languages."""

from datetime import date

import pytest

from nexus.domain.language.days import counted

TODAY = date(2026, 12, 28)  # a Monday


@pytest.mark.parametrize(
    ("asked", "days", "end"),
    [
        ("how many days until the first of June?", 155, "Tuesday 1 June 2027"),
        ("how many days until June 1st?", 155, "Tuesday 1 June 2027"),
        ("how many days are left before 15 March 2027?", 77, "Monday 15 March 2027"),
        ("how long is it until 2027-06-01?", 155, "Tuesday 1 June 2027"),
        ("combien de jours avant le 15 mars ?", 77, "Monday 15 March 2027"),
        ("dans combien de temps est le 1er février ?", 35, "Monday 1 February 2027"),
        ("combien de jours jusqu’au 01/06/2027 ?", 155, "Tuesday 1 June 2027"),
        ("ch7al mn nhar b9a l 20 yanayer?", 23, "Wednesday 20 January 2027"),
        ("chhal b9a l 15 mars?", 77, "Monday 15 March 2027"),
        ("how many days until Christmas?", 362, "Saturday 25 December 2027"),
        ("combien de jours avant le nouvel an ?", 4, "Friday 1 January 2027"),
        ("what day is 14 May 2027?", 137, "Friday 14 May 2027"),
        ("how many weeks since 1 September?", 118, "Monday 28 December 2026"),
        ("I was born on 14 May 2005, how old am I in days?", 7898, "Monday 28 December 2026"),
        ("how many days between 3 March and 15 April?", 43, "Thursday 15 April 2027"),
        ("combien de jours entre le 20 décembre 2026 et le 5 janvier ?", 16, "Tuesday 5 January 2027"),
    ],
)
def test_the_days_are_counted(asked: str, days: int, end: str) -> None:
    told = counted(asked, TODAY)
    assert f"to {end} it is {days} days" in told, told


def test_the_weeks_and_the_years_are_said_as_well() -> None:
    told = counted("born on 14 May 2005, how old am I?", TODAY)
    assert told.startswith("(NEXUS has counted: from Saturday 14 May 2005 to Monday 28 December 2026 it is 7898 days")
    assert "which is 1128 weeks and 2 days, or 21 full years.)" in told
    assert "years" not in counted("born on 14 May 2005, how old am I in days?", TODAY)


@pytest.mark.parametrize(
    "asked",
    [
        "remind me on 5 January to call the dentist",
        "how many files are in my documents?",
        "how long is the Nile?",
        "how many days are in a week?",
        "how many days until the 31st of June?",
        "write a letter dated 14 May 2005",
        "how many may I take?",
        "",
    ],
)
def test_nothing_is_counted_that_was_not_asked(asked: str) -> None:
    assert counted(asked, TODAY) == ""
