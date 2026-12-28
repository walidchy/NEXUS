import time
from datetime import UTC, datetime

import pytest

from nexus.application.starters import told
from nexus.domain.language.text import words
from nexus.domain.language.types import Language, Schedule, Threshold
from nexus.domain.language.when import clock, duration, find_trigger
from nexus.domain.workflow import FileChange, Manual, SystemEvent, next_time


@pytest.mark.parametrize(
    ("say", "days", "at"),
    [
        ("every weekday at 9", (0, 1, 2, 3, 4), "09:00"),
        ("every day at 7:30", (0, 1, 2, 3, 4, 5, 6), "07:30"),
        ("every monday at 8 am", (0,), "08:00"),
        ("every sunday at 9pm", (6,), "21:00"),
        ("each morning", (0, 1, 2, 3, 4, 5, 6), "08:00"),
        ("tous les jours à 9h30", (0, 1, 2, 3, 4, 5, 6), "09:30"),
        ("tous les lundis et mercredis à 8h", (0, 2), "08:00"),
        ("en semaine à 18h", (0, 1, 2, 3, 4), "18:00"),
        ("chaque vendredi à midi", (4,), "12:00"),
        ("kol nhar m3a 9", (0, 1, 2, 3, 4, 5, 6), "09:00"),
        ("kol tnin m3a 10", (0,), "10:00"),
        ("at 9 every weekday", (0, 1, 2, 3, 4), "09:00"),
    ],
)
def test_schedules(say: str, days: tuple[int, ...], at: str) -> None:
    found = find_trigger(words(say))
    assert found is not None
    assert found.trigger == Schedule(days=days, at=(at,))


@pytest.mark.parametrize(
    ("say", "minutes"),
    [("every 15 minutes", 15), ("every hour", 60), ("toutes les 2 heures", 120), ("kol 30 d9i9a", 30)],
)
def test_intervals(say: str, minutes: int) -> None:
    found = find_trigger(words(say))
    assert found is not None
    assert found.trigger == Schedule(every_minutes=minutes)


@pytest.mark.parametrize(
    ("say", "expected"),
    [
        ("when cpu goes above 90% for 2 minutes", Threshold(metric="cpu", value=90, hold_seconds=120)),
        ("if the battery drops below 20%", Threshold(metric="battery", above=False, value=20)),
        ("quand la mémoire dépasse 85 % pendant 5 minutes", Threshold(metric="memory", value=85, hold_seconds=300)),
        ("ila cpu fat 90%", Threshold(metric="cpu", value=90)),
    ],
)
def test_thresholds(say: str, expected: Threshold) -> None:
    found = find_trigger(words(say))
    assert found is not None
    assert found.trigger == expected


@pytest.mark.parametrize(
    "say", ["prepare Sentinel AI", "what happens when I click", "open the days folder", "if you can, open Chrome", ""]
)
def test_no_trigger_where_there_is_none(say: str) -> None:
    assert find_trigger(words(say)) is None


@pytest.mark.parametrize(
    ("say", "minutes"),
    [("in 20 minutes", 20), ("dans une heure", 60), ("mn b3d 10 d9ay9", 10), ("30s", 0.5), ("1.5 hours", 90)],
)
def test_durations(say: str, minutes: float) -> None:
    found = duration(words(say))
    assert found is not None
    assert found[0] == pytest.approx(minutes)


@pytest.mark.parametrize("say", ["25", "9:75", "24h", "hello"])
def test_impossible_times(say: str) -> None:
    assert clock(words(say), 0) is None


def local(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute).astimezone()


def test_next_time_moves_to_the_following_day() -> None:
    nine = Schedule(days=(0, 1, 2, 3, 4), at=("09:00",))
    assert next_time(nine, local(24, 8)) == local(24, 9)  # a Thursday
    assert next_time(nine, local(24, 9)) == local(25, 9)
    assert next_time(nine, local(25, 10)) == local(28, 9)  # the weekend is skipped


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows cannot change the time zone of one program")
def test_next_time_keeps_the_wall_clock_when_clocks_change(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    try:
        daily = Schedule(at=("09:00",))
        before = datetime(2026, 3, 28, 12, tzinfo=UTC)
        following = next_time(daily, before)
        assert following is not None
        assert (following.astimezone().hour, following.utcoffset().total_seconds()) == (9, 7200)
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_schedule_without_a_time_never_runs() -> None:
    assert next_time(Schedule(days=(), at=("09:00",)), local(24, 8)) is None


def test_descriptions() -> None:
    weekdays, days = Schedule(days=(0, 1, 2, 3, 4), at=("09:00",)), Schedule(days=(0, 5), at=("09:00", "18:00"))
    assert told(weekdays) == "Every weekday at 09:00"
    assert told(days) == "Every Monday, Saturday at 09:00, 18:00"
    assert told(days, Language.FRENCH) == "Chaque lundi, samedi à 09:00, 18:00"
    assert told(weekdays, Language.DARIJA) == "Mn tnin l jem3a f 09:00"
    assert told(Schedule(at=("07:30",)), Language.DARIJA) == "Kol nhar f 07:30"
    assert told(Schedule(every_minutes=120)) == "Every 2 h"
    assert told(Schedule(every_minutes=60)) == "Every hour"
    assert told(Schedule(every_minutes=90)) == "Every 90 minutes"
    full = Threshold(metric="memory", above=True, value=90, hold_seconds=60)
    assert told(full) == "When the memory stays above 90% for 60 s"
    assert told(full, Language.FRENCH) == "Quand la mémoire reste au-dessus de 90 % pendant 60 s"
    assert told(FileChange(folder="/home/walid/Downloads", pattern="*.pdf")) == "When *.pdf changes in Downloads"
    assert told(SystemEvent(event="plan_failed")) == "When a plan fails"
    assert told(Manual()) == "When you start it"
