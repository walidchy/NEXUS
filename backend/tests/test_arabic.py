"""Darija typed in Arabic letters, or written by a hearing model, is read like Darija typed in Latin letters.

`darija_twins.json` holds the same order twice: once in Latin letters, and in Arabic letters the way people type
it. A third of the orders was set aside before any rule was written (`held_out`), to count what the rules do
with sentences they were not made for. The counts are in `docs/REPORT-0.2.md`.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from nexus.domain.language import Grammar, control
from nexus.domain.language.names import Named
from nexus.domain.language.text import words
from nexus.domain.language.things import Catalogue
from nexus.domain.language.types import Kind
from nexus.voice.commands import command_of


def app(name: str, *aliases: str) -> Named:
    return Named.of(Kind.APP, name.casefold(), name, aliases)


def project(identity: str, name: str) -> Named:
    return Named.of(Kind.PROJECT, identity, name, ())


CATALOGUE = Catalogue(
    projects=(project("sentinel-ai", "Sentinel AI"), project("devbrain-ai", "DevBrain-AI"), project("canzi", "Canzi")),
    apps=(
        app("Google Chrome", "chrome"),
        app("Firefox"),
        app("Visual Studio Code", "vs code", "vscode"),
        *(app(name) for name in ("Calculator", "WhatsApp", "Spotify", "Notepad", "Docker Desktop")),
    ),
    roles={"sentinel-ai": frozenset({"backend", "frontend"}), "canzi": frozenset({"backend"})},
    browsers=frozenset({"google chrome", "firefox"}),
)
GRAMMAR = Grammar(CATALOGUE)
TWINS = json.loads((Path(__file__).parent / "darija_twins.json").read_text(encoding="utf-8"))
# What follows these verbs is the user's own words. They stay in the letters they were typed in.
DICTATED = {"remember", "forget", "recall", "review", "search", "find", "play", "create", "control", "remind", "ask"}


def reading(text: str) -> dict[str, Any]:
    """What NEXUS makes of a sentence, without the words that are the user's own."""
    if word := command_of(text):
        # What is said to NEXUS itself is answered from the fixed list, before the sentence is read.
        return {"word": word}
    found = GRAMMAR.read(text)
    goals = [
        {
            "verb": goal.verb.value,
            "target": f"{goal.target.kind.value}:{goal.target.id}" if goal.target else None,
            "using": goal.using.id if goal.using else None,
            "minutes": goal.minutes,
            "text": bool(goal.text) if goal.verb.value in DICTATED else goal.text,
        }
        for goal in found.goals
    ]
    return {
        "goals": goals,
        "unclear": [item.reason for item in found.unclear],
        "refused": [goal.verb.value for goal in found.refused],
        "when": found.trigger.model_dump(mode="json") if found.trigger else None,
    }


def read(text: str) -> list[str]:
    found = GRAMMAR.read(text)
    return [
        " ".join(
            part
            for part in (
                goal.verb.value,
                f"{goal.target.kind.value}:{goal.target.id}" if goal.target else "",
                f"{goal.minutes:g}min" if goal.minutes is not None else "",
                goal.text,
            )
            if part
        )
        for goal in found.goals
    ] + [f"?{item.reason}" for item in found.unclear]


@pytest.mark.parametrize(
    ("latin", "arabic"),
    [(twin["latin"], spelling) for twin in TWINS for spelling in twin["arabic"]],
)
def test_arabic_letters_are_read_like_latin_ones(latin: str, arabic: str) -> None:
    wanted = reading(latin)
    assert wanted.get("word") or wanted["goals"] or wanted["refused"], "the Latin twin itself must be an order"
    assert reading(arabic) == wanted


# -- the letters ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "keys"),
    [
        # The marks above and below the letters do not cut a word in two.
        ("قلّب على بايثون", ["9lb", "3la", "baiton"]),
        ("شكراً", ["chokran"]),
        # Darija says the article with one letter, and many write it that way.
        ("لميكرو", ["micro"]),
        ("لخميس", ["khmis"]),
        # The article in Arabic letters, tied to a word that stayed in Latin ones.
        ("الbackend", ["backend"]),
    ],
)
def test_a_word_is_one_word(typed: str, keys: list[str]) -> None:
    assert [word.key for word in words(typed)] == keys


@pytest.mark.parametrize(
    ("said", "means"),
    [
        # A program that runs has no entry in a catalogue. Its name is found by its sound.
        ("سد كروم", ["stop process:chrome"]),
        ("واش فايرفوكس محلول؟", ["check process:firefox"]),
        # A name said letter by letter is written as small words. Together they are the name.
        ("حل ليا في اس كود", ["open app:visual studio code"]),
        # The names of things are written by their sound.
        ("ديماري الباكاند ديال كانزي", ["start task:canzi:backend"]),
        ("ديماري الباكيند ديال كانزي", ["start task:canzi:backend"]),
        ("حبس الفرونتاند ديال سنتينل", ["stop task:sentinel-ai:frontend"]),
        # `ka`, which says that something is being done, loses its vowel in Arabic letters.
        ("واش كتسمعني", ["about microphone"]),
        ("ما تحلش كروم", []),
    ],
)
def test_names_and_verbs_are_found_by_what_carries_them(said: str, means: list[str]) -> None:
    assert read(said) == means


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("كتاب جديد", ["?no_action"]),  # a book, not `kteb`: the long vowel is part of the word
        ("خدام", ["?no_action"]),  # running, not `khdem`
        ("حال الطقس", ["?no_action"]),  # the state of the weather, not `7ell`
    ],
)
def test_a_long_vowel_is_part_of_the_word(said: str, means: list[str]) -> None:
    assert read(said) == means


# -- numbers ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "minutes"),
    [
        ("fekkerni mn b3d khamsa d9ay9 bach nakol", 5),
        ("fekkerni mn b3d 3echra d d9ay9", 10),
        ("fekkerni mn b3d khamsa w 3echrin d9i9a", 25),
        ("fekkerni mn b3d sa3a bach nsali", 60),
        ("fekkerni mn b3d ness sa3a", 30),
        ("fekkerni mn b3d rbe3 sa3a", 15),
        ("fekkerni mn b3d sa3a w ness", 90),
        ("fekkerni mn b3d sa3tayn", 120),
        ("فكرني من بعد خمسة دقايق باش ناكل", 5),
        ("فكرني من بعد عشرة ديال الدقايق", 10),
        ("فكرني من بعد خمسة وعشرين دقيقة", 25),
        ("فكرني من بعد ساعة باش نسالي", 60),
        ("فكرني من بعد نص ساعة", 30),
        ("فكرني من بعد ربع ساعة", 15),
        ("فكرني من بعد ساعة ونص", 90),
        ("فكرني من بعد ساعتين", 120),
        ("remind me in an hour and a half to stretch", 90),
        ("rappelle-moi dans une heure et demie", 90),
    ],
)
def test_darija_counts_the_minutes(said: str, minutes: float) -> None:
    found = GRAMMAR.read(said)
    assert [(goal.verb.value, goal.minutes) for goal in found.goals] == [("remind", minutes)]


@pytest.mark.parametrize(
    ("said", "at"),
    [
        ("kol nhar f tes3oud wejjed sentinel ai", "09:00"),
        ("kol nhar f tes3oud w ness wejjed sentinel ai", "09:30"),
        ("kol nhar f tes3oud 9ell rbe3 wejjed sentinel ai", "08:45"),
        ("كل نهار ف التسعود ونص وجد سنتينل", "09:30"),
        ("كل تنين ف العشرة وجد كانزي", "10:00"),
    ],
)
def test_darija_says_the_hour(said: str, at: str) -> None:
    found = GRAMMAR.read(said)
    assert found.trigger is not None and found.trigger.model_dump(mode="json")["at"] == [at]
    assert [goal.verb.value for goal in found.goals] == ["prepare"]


@pytest.mark.parametrize("said", ["kol ness sa3a chouf wach postgres khddam", "كل نص ساعة شوف واش بوستغريس خدام"])
def test_every_half_hour(said: str) -> None:
    found = GRAMMAR.read(said)
    assert found.trigger is not None and found.trigger.model_dump(mode="json")["every_minutes"] == 30


@pytest.mark.parametrize("said", ["dir sout f khamsin", "دير الصوت ف خمسين"])
def test_the_sound_set_to_a_number_said_in_darija(said: str) -> None:
    assert [(goal.verb.value, goal.text, goal.minutes) for goal in GRAMMAR.read(said).goals] == [("volume", "set", 50)]


@pytest.mark.parametrize(
    ("said", "means"),
    [
        ("ch7al f sa3a", ["report machine:time"]),  # the hour that it is, not an hour from now
        ("fekkerni nchri sa3a", ["?no_target"]),  # a watch to buy, not an hour to wait
        ("3qel belli 3ndi mtihan f tlata", ["remember 3ndi mtihan f tlata"]),  # Tuesday, or three o'clock: his words
    ],
)
def test_a_number_is_only_read_where_one_is_expected(said: str, means: list[str]) -> None:
    assert read(said) == means


def test_a_threshold_in_darija() -> None:
    for said in ("ila cpu fat tes3in f lmya sedd chrome", "الا البروسيسور فات تسعين فالمية سد كروم"):
        found = GRAMMAR.read(said)
        assert found.trigger is not None, said
        when = found.trigger.model_dump(mode="json")
        assert (when["metric"], when["above"], when["value"]) == ("cpu", True, 90.0), said


# -- the keyboard and the windows ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "motion", "text"),
    [
        ("كتب سلام", "type", "سلام"),
        ("كتب: سلام عليكم", "type", "سلام عليكم"),
        ("كتب على الطاولة", "type", "على الطاولة"),  # what follows the verb is typed, whatever it is
        ("كليكي على OK", "click", "OK"),
        ("هبط", "scroll", ""),
        ("صغر", "minimise", ""),
        ("سد هاد الفنيترة", "close", ""),
        ("سد هاد الطاب", "close", "tab"),
        ("نزل لتحت", "scroll", ""),
        ("رجع", "press", "alt+left"),
    ],
)
def test_the_keyboard_and_the_windows_in_arabic_letters(said: str, motion: str, text: str) -> None:
    order = control.read(said)
    assert order is not None and (order.motion, order.text) == (motion, text)
    assert [goal.verb.value for goal in GRAMMAR.read(said).goals] == ["control"]


def test_a_window_named_in_arabic_letters_is_named_the_way_its_title_writes_it() -> None:
    found = GRAMMAR.read("دوز ل كروم")
    assert [(goal.verb.value, goal.text) for goal in found.goals] == [("control", "switch to chrome")]


def test_latin_orders_are_left_as_they_were() -> None:
    assert control.read("kteb salam") == control.read("كتب salam")
    assert control._in_latin("type hello") == "type hello"


# -- what is said to NEXUS itself ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "word"),
    [
        ("سير تنعس", "sleep"),
        ("بالسلامة", "sleep"),
        ("تصبح على خير", "sleep"),
        ("سكت", "quiet"),
        ("حبس", "stop"),
        ("بركة", "stop"),
        ("وقف كلشي", "halt"),
        ("طفي الميكرو", "mute"),
        ("ماتسمعنيش", "mute"),
        ("بقا معايا", "stay"),
        ("عاود ليا", "again"),
        ("آش گلتي؟", "again"),
        ("علّي صوتك", "louder"),
        ("هضر بشوية", "softer"),
        ("هضر بالتأني", "slower"),
        ("هضر بالدارجة", "speak_ary"),
        ("هضر بالفرنسية", "speak_fr"),
        ("ايه", "yes"),
        ("واخا", "yes"),
        ("وخا عافاك", "yes"),
        ("لا", "no"),
        ("ما ديرش", "no"),
    ],
)
def test_the_words_for_nexus_itself_in_arabic_letters(said: str, word: str) -> None:
    assert command_of(said) == word


@pytest.mark.parametrize("said", ["حل كروم", "سد كروم و حبس الموسيقى", "شحال ف الساعة", "ايه حل يوتوب", "كتاب"])
def test_an_order_is_not_a_word_for_nexus_itself(said: str) -> None:
    assert command_of(said) is None
