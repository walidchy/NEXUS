"""What is to happen at another time: a reminder, an order for tomorrow at eight, the computer off at eleven.

“Remind me tonight at 20h” was kept as a reminder in twenty hours, “pause the music in 20 minutes” set the volume to 20,
and “open Spotify tomorrow at 8” opened it at once.
"""

import asyncio
from datetime import datetime, timedelta

import pytest

from nexus.application.agent import at_its_time
from nexus.bootstrap import Nexus
from nexus.domain import workflow
from nexus.domain.language import grammar as reading
from nexus.domain.language import reminding
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.moment import moment_of
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.types import Schedule, Verb
from nexus.domain.workflow import next_time
from nexus.tools.base import Params, ToolError
from tests.desk import Desk
from tests.test_natural import CATALOGUE

# A Tuesday, ten past two in the afternoon.
NOW = datetime(2026, 12, 29, 14, 10).astimezone()


@pytest.fixture
def grammar(monkeypatch: pytest.MonkeyPatch) -> Grammar:
    monkeypatch.setattr(reading, "now", lambda: NOW)
    return Grammar(CATALOGUE)


# -- the moment a sentence names ------------------------------------------------------------------

MOMENTS = [
    *(
        ("at 6pm", "29 18:00"),
        ("at 7", "29 19:00"),
        ("at 9", "29 21:00"),
        ("at 3", "29 15:00"),
        ("for 7am", "30 07:00"),
    ),
    # By day nobody means two in the night.
    ("at 2", "30 14:00"),
    *(("tomorrow at 8:30", "30 08:30"), ("tomorrow at 3", "30 15:00"), ("tomorrow at noon", "30 12:00")),
    *(("tomorrow at half past eight", "30 08:30"), ("at a quarter to nine", "29 20:45"), ("at midnight", "30 00:00")),
    *(("at eight in the evening", "29 20:00"), ("at 10 tonight", "29 22:00"), ("at 1 at night", "30 01:00")),
    *(("ce soir à 20h", "29 20:00"), ("demain à 8h30", "30 08:30"), ("à huit heures du soir", "29 20:00")),
    *(("à 8 heures et demie", "29 20:30"), ("demain matin", "30 09:00"), ("le 5 janvier à 15h30", "05 15:30")),
    *(("vendredi prochain à 10h", "01 10:00"), ("la semaine prochaine", "04 09:00"), ("dans 3 jours", "01 09:00")),
    *(("next Friday at 10", "01 10:00"), ("on January 5th at 3", "05 15:00"), ("in 3 days at noon", "01 12:00")),
    *(("this afternoon", "29 15:00"), ("in the evening", "29 19:00"), ("tonight", "29 21:00")),
    *(("ghedda m3a 8 w ness", "30 08:30"), ("nhar jem3a m3a 10", "01 10:00"), ("m3a 11 d lil", "29 23:00")),
    *(("غدا مع الثامنة ونص", "30 08:30"), ("مع الستة", "29 18:00"), ("غدا فالصباح", "30 09:00")),
]


@pytest.mark.parametrize(("said", "when"), MOMENTS)
def test_the_moment_is_the_one_people_mean(said: str, when: str) -> None:
    found = moment_of(said, NOW)
    assert found is not None and f"{found.at:%d %H:%M}" == when


@pytest.mark.parametrize(
    "said",
    ["to buy milk", "in 2 hours", "dans 2h", "at 5 people", "the morning paper", "at home", "volume 20", "port 3000"],
)
def test_what_names_no_moment(said: str) -> None:
    assert moment_of(said, NOW) is None


def test_at_night_an_hour_is_the_next_one() -> None:
    night = datetime(2026, 12, 29, 1, 0).astimezone()
    assert f"{moment_of('at 3', night).at:%d %H:%M}" == "29 03:00"  # type: ignore[union-attr]
    assert f"{moment_of('tonight', NOW.replace(hour=22)).at:%d %H:%M}" == "29 23:10"  # type: ignore[union-attr]


# -- what somebody wants to be reminded of --------------------------------------------------------

REMINDERS = [
    ("tomorrow at 8:30 to call Youssef", "30 08:30", "call Youssef"),
    ("to call Youssef tomorrow at half past eight", "30 08:30", "call Youssef"),
    ("tomorrow to call Youssef at 8:30", "30 08:30", "call Youssef"),
    ("to call the dentist at 5 before he closes", "29 17:00", "call the dentist before he closes"),
    # Behind “that” is what it is about, and not when.
    ("tomorrow that the exam is on Friday at 9", "30 09:00", "the exam is on Friday at 9"),
    ("at 4 that the meeting is at 5", "29 16:00", "the meeting is at 5"),
    ("ghedda bli 3ndi imti7an nhar jem3a m3a 9", "30 09:00", "3ndi imti7an nhar jem3a m3a 9"),
    ("that the rent is due on Friday", "", "the rent is due on Friday"),
    ("to buy milk", "", "buy milk"),
    ("on Friday to pay the rent", "01 09:00", "pay the rent"),
    ("about the exam tomorrow at 8", "30 08:00", "the exam"),
    ("ce soir à 20h de sortir la poubelle", "29 20:00", "sortir la poubelle"),
    ("غدا مع الثامنة ونص نعيط ليوسف", "30 08:30", "نعيط ليوسف"),
    ("to buy the morning paper at 5", "29 17:00", "buy the morning paper"),
    ("in 20 minutes to call mom", "20", "call mom"),
    ("to take the cake out in half an hour", "30", "take the cake out"),
    ("dans une heure et demie de partir", "90", "partir"),
    ("من هنا ساعة نشرب الما", "60", "نشرب الما"),
]


@pytest.mark.parametrize(("said", "when", "what"), REMINDERS)
def test_a_reminder_has_its_time_and_what_it_is_about(said: str, when: str, what: str) -> None:
    said = with_digits(said)
    found = reminding.read(said, tokens_of(said).words, NOW)
    told = f"{found.at:%d %H:%M}" if found.at else f"{found.minutes:g}" if found.minutes else ""
    assert (told, found.message) == (when, what)


@pytest.mark.parametrize(
    ("said", "at", "what"),
    [
        ("remind me at 6pm to call mom", "2026-12-29T18:00", "call mom"),
        ("remind me on Friday at 10 to go to the dentist", "2027-01-01T10:00", "go to the dentist"),
        ("set a reminder for 5pm: meeting", "2026-12-29T17:00", "meeting"),
        ("fekkerni ghedda m3a 8 n3eyyet l Youssef", "2026-12-30T08:00", "n3eyyet l Youssef"),
        # Whoever wants to be woken sleeps until the morning.
        ("wake me up at 7", "2026-12-30T07:00", "Time to get up."),
        ("réveille-moi à 7h", "2026-12-30T07:00", "C'est l'heure de te lever."),
        ("fiye9ni m3a 6", "2026-12-30T06:00", "Hada howa lwe9t, fi9."),
        ("set an alarm for 7", "2026-12-30T07:00", "Time to get up."),
    ],
)
def test_a_reminder_at_an_hour_waits_for_no_model(grammar: Grammar, said: str, at: str, what: str) -> None:
    found = grammar.read(said)
    assert [(goal.verb, goal.destination, goal.text) for goal in found.goals] == [(Verb.REMIND, at, what)]
    assert plain(grammar, found) and found.trigger is None


@pytest.mark.parametrize(
    ("said", "minutes", "before", "day", "what"),
    [
        ("remind me an hour before the exam tomorrow", 60, "exam", "2026-12-30", None),
        (
            "remind me to take my laptop 30 minutes before the meeting tomorrow",
            30,
            "meeting",
            "2026-12-30",
            "take my laptop",
        ),
        ("remind me before the meeting", 30, "meeting", None, None),
        ("rappelle-moi une heure avant l'examen de demain", 60, "examen", "2026-12-30", None),
        ("rappelle-moi 10 minutes avant la réunion de prendre mon PC", 10, "réunion", None, "prendre mon PC"),
        ("fekkerni 9bel l imti7an b sa3a", 60, "imti7an", None, None),
        ("فكرني قبل الامتحان بساعة", 60, "الامتحان", None, None),
    ],
)
def test_a_reminder_ahead_of_something(
    grammar: Grammar, said: str, minutes: float, before: str, day: str | None, what: str | None
) -> None:
    """“In an hour” was all that was read of “an hour before the exam”."""
    (goal,) = grammar.read(said).goals
    assert (goal.minutes, goal.before, goal.destination, goal.text) == (minutes, before, day, what)


@pytest.mark.parametrize(
    ("said", "at", "what"),
    [
        ("remind me to call the bank before 4", "2026-12-29T15:30", "call the bank"),
        (
            "remind me to call the dentist at 5 before he closes",
            "2026-12-29T17:00",
            "call the dentist before he closes",
        ),
        ("remind me tomorrow at 8 to call mom before the exam", "2026-12-30T08:00", "call mom before the exam"),
    ],
)
def test_before_is_not_always_the_calendar(grammar: Grammar, said: str, at: str, what: str) -> None:
    (goal,) = grammar.read(said).goals
    assert (goal.before, goal.destination, goal.text) == (None, at, what)


@pytest.mark.parametrize(
    ("said", "at", "what"),
    [
        (
            "I have to call Youssef tomorrow at 8:30 in the morning, please don't let me forget it",
            "2026-12-30T08:30",
            "call Youssef",
        ),
        ("Jarvis, don't let me forget to pay the rent tomorrow at 10", "2026-12-30T10:00", "pay the rent"),
        ("I need to buy bread at 6pm, make sure I don't forget", "2026-12-29T18:00", "buy bread"),
        ("je dois payer le loyer demain à 10h, ne me laisse pas oublier", "2026-12-30T10:00", "payer le loyer"),
        ("il faut que j'appelle Sara ce soir à 19h, ne me laisse pas l'oublier", "2026-12-29T19:00", "appeler Sara"),
        ("khassni n3eyyet l mama l3chiya m3a 6, matkhellinich nensa", "2026-12-29T18:00", "n3eyyet l mama"),
        ("خاصني نعيط لماما العشية مع الستة، متخلينيش ننسى", "2026-12-29T18:00", "نعيط لماما"),
        ("خاصني نخلص الكرا غدا مع العشرة ما تخلينيش ننسى", "2026-12-30T10:00", "نخلص الكرا"),
        # Something that is planned is told in time for it, and on that day it is not tomorrow any more.
        ("I have a meeting tomorrow at 10, don't let me forget", "2026-12-30T09:30", "I have a meeting at 10"),
        ("remind me that the exam is on Friday at 9", "2027-01-01T08:30", "the exam is on Friday at 9"),
        ("rappelle-moi que j'ai un examen demain à 14h", "2026-12-30T13:30", "j'ai un examen à 14h"),
    ],
)
def test_what_is_not_to_be_forgotten(grammar: Grammar, said: str, at: str, what: str) -> None:
    """A model on the computer said to the first of these: “I have scheduled a reminder”, and had done nothing."""
    found = grammar.read(said)
    assert [(goal.verb, goal.destination, goal.text) for goal in found.goals] == [(Verb.REMIND, at, what)]
    assert plain(grammar, found) and found.text == said


@pytest.mark.parametrize(
    "said", ["I forgot my password", "forget it", "what did I forget?", "don't forget the milk, he said"]
)
def test_other_sentences_about_forgetting_are_no_reminders(grammar: Grammar, said: str) -> None:
    assert Verb.REMIND not in [goal.verb for goal in grammar.read(said).goals]


def test_every_week_is_said_with_every(grammar: Grammar) -> None:
    assert grammar.read("remind me on Friday at 10 to rest").trigger is None
    weekly = Schedule(days=(4,), at=("10:00",))
    assert grammar.read("remind me on Fridays at 10 to rest").trigger == weekly
    assert grammar.read("remind me every Friday at 10 to rest").trigger == weekly


async def test_reminders_are_listed_and_taken_back(desk: Desk) -> None:
    async def told(text: str) -> str:
        return (await desk.ask(text))[1]

    assert await told("what are my reminders?") == "You have no reminders."
    assert (await told("remind me tomorrow at 8:30 to call Youssef")).endswith("I will remind you tomorrow at 08:30.")
    await told("rappelle-moi demain à 18h de sortir la poubelle")
    await told("remind me in 3 days at noon to pay the rent")
    listed = await told("what are my reminders?")
    assert "“call Youssef” tomorrow at 08:30; “sortir la poubelle” tomorrow at 18:00; “pay the rent”" in listed
    # Three were set a moment ago, so nobody can tell which one is meant.
    assert (await told("cancel the reminder")).startswith("Which one? “call Youssef”")
    assert await told("cancel the reminder about the rent") == "I took back “pay the rent”."
    assert await told("supprime le rappel de 18h") == "J'ai retiré « sortir la poubelle »."
    assert await told("undo that") and "poubelle" in await told("what are my reminders?")
    assert await told("delete all my reminders") == "I took back all 2 reminders."
    assert desk.nexus.reminders.upcoming() == [] and desk.model.asked == []


async def test_what_no_reminder_can_be(desk: Desk, nexus: Nexus) -> None:
    remind = nexus.registry.get("reminder.set")

    def validated(**given: object) -> Params:
        return nexus.registry.validate("reminder.set", given)

    for given, why in (
        ({"message": "x"}, "Say when"),
        ({"message": "x", "day": "week"}, "no single day"),
        ({"message": "x", "day": "today", "at": "0:00"}, "has passed"),
        ({"message": "x", "minutes": 60 * 24 * 400}, "a year ahead"),
    ):
        with pytest.raises(ToolError, match=why):
            await remind.run(validated(**given), nexus.box)
    # Without a day, an hour that has passed is the one of tomorrow.
    await remind.run(validated(message="x", at="0:00"), nexus.box)
    (kept,) = nexus.reminders.upcoming()
    assert datetime.fromisoformat(kept["due_at"]).astimezone().hour == 0


# -- a small model and the clock ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "tool", "given", "meant"),
    [
        # It cannot count the minutes until tomorrow at half past eight.
        (
            "I must not forget to call Youssef tomorrow at 8:30, remind me",
            "reminder.set",
            {"message": "call Youssef", "minutes": 510},
            {"message": "call Youssef", "at": "08:30", "day": "1"},
        ),
        # It left the hour out, and it took the afternoon for the night.
        (
            "zid f l'agenda 9ahwa m3a Sara ghedda m3a tlata w ness",
            "calendar.add",
            {"title": "Café", "day": "tomorrow", "minutes": 30},
            {"title": "Café", "day": "1", "at": "15:30", "minutes": 30},
        ),
        (
            "put it in my calendar at 5",
            "calendar.add",
            {"title": "Call", "day": "friday"},
            {"at": "17:00", "day": "friday"},
        ),
        # No hour was named, so it is as the model says.
        ("add my holiday to the calendar", "calendar.add", {"title": "Holiday", "day": "friday"}, {"day": "friday"}),
        ("write it at 5", "files.write", {"path": "a.txt"}, {"path": "a.txt"}),
    ],
)
def test_the_time_is_read_where_the_user_said_it(said: str, tool: str, given: dict, meant: dict) -> None:
    arguments = at_its_time({"name": tool, "arguments": given}, said)["arguments"]
    if meant.get("day") == "1":
        meant = {**meant, "day": f"{datetime.now().astimezone() + timedelta(days=1):%Y-%m-%d}"}
    assert {**arguments, **meant} == arguments and ("minutes" in arguments) == ("minutes" in meant)


# -- an order for later ---------------------------------------------------------------------------

LATER = [
    ("open Spotify tomorrow at 8", "2026-12-30", "08:00", "open Spotify"),
    ("tomorrow at 8 open Spotify", "2026-12-30", "08:00", "open Spotify"),
    ("Jarvis, open Spotify at 8pm please", "2026-12-29", "20:00", "open Spotify"),
    ("ouvre Spotify demain à 8h", "2026-12-30", "08:00", "ouvre Spotify"),
    ("7ell Spotify ghedda m3a 8", "2026-12-30", "08:00", "7ell Spotify"),
    ("حل سبوتيفاي مع الثمنية", "2026-12-29", "20:00", "حل سبوتيفاي"),
    ("open Spotify on Monday at 8", "2027-01-04", "08:00", "open Spotify"),
    ("close Chrome at 11pm", "2026-12-29", "23:00", "close Chrome"),
    ("pause the music in 20 minutes", "2026-12-29", "14:30", "pause the music"),
    ("ferme Chrome dans une heure", "2026-12-29", "15:10", "ferme Chrome"),
    ("lock the computer at 6pm", "2026-12-29", "18:00", "lock the computer"),
    ("set the volume to 30 at 8pm", "2026-12-29", "20:00", "set the volume to 30"),
    ("play some jazz at 7pm", "2026-12-29", "19:00", "play some jazz"),
    ("tfi l-musique m3a 11", "2026-12-29", "23:00", "tfi l-musique"),
    ("tfi sout m3a 11", "2026-12-29", "23:00", "tfi sout"),
    ("mute the sound at 11", "2026-12-29", "23:00", "mute the sound"),
]


@pytest.mark.parametrize(("said", "on", "at", "order"), LATER)
def test_an_order_for_later_is_not_for_now(grammar: Grammar, said: str, on: str, at: str, order: str) -> None:
    found = grammar.read(said)
    assert found.trigger == Schedule(on=on, at=(at,)) and found.text == said
    assert {goal.source for goal in found.goals} == {order}
    assert not plain(grammar, found)


@pytest.mark.parametrize(
    "said",
    [
        *(
            "set the volume to 20",
            "volume at 20",
            "mets le volume à 20",
            "play Midnight City",
            "play Meet Me at Midnight",
        ),
        *(
            "play Friday I am in love",
            "play 24K Magic",
            "open Spotify",
            "search YouTube for news at 8",
            "open port 3000",
        ),
        *(
            "book a table tomorrow at 8",
            "find a flight tomorrow at 8",
            "don't open Spotify at 8",
            "what do I have at 3",
        ),
    ],
)
def test_what_only_looks_like_one(grammar: Grammar, said: str) -> None:
    assert grammar.read(said).trigger is None


@pytest.mark.parametrize(
    ("said", "minutes"),
    [
        ("shut down the computer at 11pm", 530),
        ("éteins l'ordinateur à 23h", 530),
        ("tfi l pc m3a 11", 530),
        ("shut down the computer in half an hour", 30),
        ("restart the computer in 1 hour and 20 minutes", 80),
        ("éteins l'ordinateur dans une demi-heure", 30),
    ],
)
def test_the_computer_goes_off_when_it_was_said(grammar: Grammar, said: str, minutes: float) -> None:
    (goal,) = grammar.read(said).goals
    assert (goal.verb, goal.minutes) == (Verb.POWER, pytest.approx(minutes))


def test_twenty_minutes_are_no_loudness(grammar: Grammar) -> None:
    found = grammar.read("play some music tomorrow at 9")
    assert [(goal.verb, goal.text) for goal in found.goals] == [(Verb.PLAY, "music mix")] and not found.unclear
    assert found.trigger == Schedule(on="2026-12-30", at=("09:00",))


async def test_it_is_taken_on_at_once_and_done_once(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    nexus = desk.nexus
    plan, said = await desk.ask("open Spotify tomorrow at 8")
    assert plan is None and said == "All right. Tomorrow at 08:00: open Spotify."
    (kept,) = nexus.automations.all()
    assert kept["enabled"] and kept["when"] == ["Tomorrow at 08:00"] and desk.host.opened == []
    # “No, never mind” right after it is about that.
    _, said = await desk.ask("never mind", go_on=True)
    assert said == "All right, I leave it." and nexus.automations.all() == []

    await desk.ask("open Spotify tomorrow at 8")
    tomorrow = datetime.now().astimezone() + timedelta(days=1)
    watcher = asyncio.create_task(nexus.automations._watch_time())
    await asyncio.sleep(0.05)
    assert desk.host.opened == []
    monkeypatch.setattr("nexus.application.automations.now", lambda: tomorrow.replace(hour=8, minute=0, second=1))
    nexus.automations._changed.set()
    async with asyncio.timeout(10):
        while nexus.automations.all():
            nexus.automations._changed.set()
            await asyncio.sleep(0.02)
    watcher.cancel()
    assert len(desk.host.opened) == 1, "it was opened once, and nothing is left to do it again"


async def test_what_was_missed_is_told_and_not_done(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    nexus = desk.nexus
    await desk.ask("open Spotify tomorrow at 8")
    evening = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=20)
    monkeypatch.setattr("nexus.application.automations.now", lambda: evening)
    watcher = asyncio.create_task(nexus.automations._watch_time())
    async with asyncio.timeout(10):
        while nexus.automations.all():
            await asyncio.sleep(0.02)
    watcher.cancel()
    assert desk.host.opened == []
    assert nexus.notifications.recent()[0]["title"] == "Open Spotify: the computer was not on at 08:00"


def test_once_is_once() -> None:
    once = Schedule(on="2026-12-30", at=("08:00",))
    at = datetime(2026, 12, 30, 8).astimezone()
    assert next_time(once, NOW) == at and next_time(once, at) is None and workflow.the_once(once) == at
    assert workflow.the_once(Schedule(at=("08:00",))) is None


@pytest.mark.parametrize("hour", [0, 4, 10, 18, 23])
def test_an_hour_on_another_day_is_by_daylight_whenever_it_is_said(hour: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """After midnight, “at 5” on Friday was five in the morning."""
    moment = datetime.now().astimezone().replace(hour=hour, minute=20)
    monkeypatch.setattr("nexus.application.agent.now", lambda: moment)
    given = {"title": "Call", "day": "friday"}
    meant = at_its_time({"name": "calendar.add", "arguments": given}, "put it in my calendar at 5")["arguments"]
    assert (meant["at"], meant["day"]) == ("17:00", "friday")
