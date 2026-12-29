"""What people say, in three languages, and what NEXUS makes of it."""

import json
import time
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nexus.domain.language import Grammar
from nexus.domain.language.glossary import meanings
from nexus.domain.language.grammar import Catalogue
from nexus.domain.language.names import Named
from nexus.domain.language.text import aloud, brief, complete, fold, plain, words
from nexus.domain.language.types import Kind, Verb


def project(id: str, name: str, *aliases: str) -> Named:
    return Named.of(Kind.PROJECT, id, name, aliases)


CATALOGUE = Catalogue(
    projects=(
        project("sentinel-ai", "Sentinel AI"),
        project("devbrain-ai", "DevBrain-AI"),
        project("canzi", "Canzi", "the shop"),
        project("food-relay", "Food Relay"),
        project("lifeos", "LifeOS"),
    ),
    apps=(Named.of(Kind.APP, "google chrome", "Google Chrome"), Named.of(Kind.APP, "spotify", "Spotify")),
    roles={"sentinel-ai": frozenset({"backend", "frontend"}), "canzi": frozenset({"backend"})},
)
grammar = Grammar(CATALOGUE)


def read(text: str) -> list[str]:
    found = grammar.read(text)
    goals = []
    for goal in found.goals:
        parts = [goal.verb.value]
        if goal.target:
            parts.append(f"{goal.target.kind.value}:{goal.target.id}")
        if goal.text and goal.verb not in {Verb.EXPLAIN}:
            parts.append(goal.text)
        goals.append(" ".join(parts))
    return goals + [f"?{item.reason}" for item in found.unclear]


SENTENCES = json.loads((Path(__file__).parent / "sentences.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SENTENCES, ids=lambda case: case["say"])
def test_sentences(case: dict[str, object]) -> None:
    assert read(str(case["say"])) == case["means"]


@pytest.mark.parametrize("case", [case for case in SENTENCES if "in" in case], ids=lambda case: case["say"])
def test_language_of_the_reply(case: dict[str, object]) -> None:
    assert grammar.read(str(case["say"])).language == case["in"]


def test_the_example_of_the_specification() -> None:
    order = (
        "JARVIS, prépare mon environnement de développement pour Sentinel AI, vérifie PostgreSQL, "
        "démarre le backend et ouvre mon projet."
    )
    assert read(order) == [
        "prepare project:sentinel-ai",
        "check service:postgresql",
        "start task:sentinel-ai:backend",
        "open project:sentinel-ai",
    ]


def test_an_unknown_project_is_never_replaced_by_the_current_one() -> None:
    current = Grammar(Catalogue(projects=CATALOGUE.projects, roles=CATALOGUE.roles, current="sentinel-ai"))
    found = current.read("stop the backend of Foobar")
    assert not found.goals
    assert found.unclear[0].reason == "unknown_target"


def test_two_names_that_fit_are_a_question() -> None:
    twins = Grammar(Catalogue(projects=(project("shop-api", "Shop API"), project("shop-web", "Shop Web"))))
    found = twins.read("open shop")
    assert found.unclear[0].reason == "ambiguous"
    assert {option.id for option in found.unclear[0].options} == {"shop-api", "shop-web"}


def test_every_part_that_was_not_read_is_reported() -> None:
    found = grammar.read("prepare Canzi and juggle three oranges and open Spotify")
    assert [goal.verb for goal in found.goals] == [Verb.PREPARE, Verb.OPEN]
    assert "juggle three oranges" in found.unclear[0].source


@given(st.text(max_size=200))
@settings(max_examples=300, deadline=None)
def test_no_text_breaks_the_grammar(text: str) -> None:
    found = grammar.read(text)
    assert found.text == text
    assert all(goal.verb in Verb for goal in found.goals)


@given(st.text(max_size=80))
def test_folding_twice_changes_nothing(text: str) -> None:
    assert fold(fold(text)) == fold(text)


@given(st.text(max_size=120))
def test_words_point_back_into_the_sentence(text: str) -> None:
    straight = text.replace("’", "'").replace("ʼ", "'")
    assert all(straight[word.start : word.end] == word.text for word in words(text))


def test_reading_is_instant() -> None:
    started = time.perf_counter()
    for case in SENTENCES:
        grammar.read(str(case["say"]))
    assert (time.perf_counter() - started) / len(SENTENCES) < 0.02


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("invoice\u202efdp.exe", "invoicefdp.exe"),
        ("\u2066a\u2069 \u202bb\u202c", "a b"),
        ("no\u200bspace\ufeff", "nospace"),
        ("bell\x07 and escape\x1b[31m", "bell and escape[31m"),
        ("two\nlines\tand a tab", "two\nlines\tand a tab"),
        ("حلّ ليا كروم", "حلّ ليا كروم"),
        ("\U0001f468\u200d\U0001f469\u200d\U0001f467", "\U0001f468\u200d\U0001f469\u200d\U0001f467"),
    ],
)
def test_nothing_unseen_stays_in_a_text(written: str, shown: str) -> None:
    assert plain(written) == shown
    assert plain(shown) == shown


def test_a_long_text_is_quoted_by_its_beginning() -> None:
    assert brief("open Chrome") == "open Chrome"
    cut = brief("frobnicate " + "the blorp and " * 20)
    assert cut == "frobnicate the blorp and the blorp and the blorp and the blorp and the blorp…"
    assert len(brief("a" * 500)) == 80
    assert brief("a" * 500).endswith("a…")


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("Paris.", "Paris."),
        ("It is 3.5 GB. That is a lot! And more? Yes.", "It is 3.5 GB. That is a lot!"),
        (
            "One line\nand another one. Then a second sentence.\n\nThen a third.",
            "One line and another one. Then a second sentence.",
        ),
        ("واش بغيتي؟ نعاونك. ونزيد.", "واش بغيتي؟ نعاونك."),
        ("Call Mr. Alaoui on Monday. Then Dr. Smith. Bye.", "Call Mr. Alaoui on Monday. Then Dr. Smith."),
        ("1. Open it. 2. Close it. 3. Done.", "1. Open it. 2. Close it."),
        ("**July** sold best, says `sales.csv`. More.", "July sold best, says sales.csv. More."),
        ("# Title\n- one.\n- two.\n- three.", "Title one. two."),
        ("2 ** 3 is 8, in my_file_name.py.", "2 ** 3 is 8, in my_file_name.py."),
        ("", ""),
    ],
)
def test_what_is_said_aloud_is_the_beginning_of_what_was_written(written: str, said: str) -> None:
    assert aloud(written) == said


@pytest.mark.parametrize(
    ("said", "known"),
    [
        ("sawb liya dossier smito Khdma f Documents", {"sawb = make", "liya = for me", "smito = named", "f = in"}),
        (
            "goul liya imta khassni nkhelles lkra",
            {"goul = tell", "imta = when", "khassni = I have to", "nkhelles = pay"},
        ),
        ("بغيت تقلب ليا على دروس", {"بغيت = I want", "تقلب = search", "ليا = for me"}),
        ("علاش البيسي تقيل", {"علاش = why", "تقيل = slow"}),
        ("ghadi njib tsawer", {"ghadi = will", "njib = get", "tsawer = pictures"}),
        ("rejje3 les fichiers li msse7t lbare7", {"rejje3 = bring back", "msse7t = delete", "lbare7 = yesterday"}),
        ("fin 7ettina dakchi li ktebti", {"7ettina = put", "ktebti = write"}),
        ("قلب ليا على فندق", {"قلب = search", "ليا = for me"}),
        ("قلبي كيضرني", {"قلبي = heart"}),
        ("7iyed li tkerrerou, 3la 7sab no3 dyalhom", {"tkerrerou = double", "no3 = kind"}),
        # A name is no word that looks like it: « لسارة » is not “left”. And “with ten” is an hour.
        ("سيفط لسارة ميل", {"لسارة = to Sara (a name)", "ميل = e-mail"}),
        ("شنو بغا أحمد فالميل ديالو", {"أحمد = Ahmed (a name)", "الميل = e-mail", "ديالو = his"}),
        ("jawbo gol lih bli lkhmis m3a 10 mezyan", {"jawbo = answer him", "m3a 10 = at that hour", "mezyan = good"}),
        ("jawbha", {"jawbha = answer her"}),
        ("chno talbat mni", {"talbat = order, ask for", "mni = from me"}),
        ("زيد قهوة مع سارة", {"زيد = add, more", "مع = with", "سارة = Sara (a name)"}),
    ],
)
def test_the_words_of_darija_are_given_their_meaning(said: str, known: set[str]) -> None:
    """For a model that runs on a laptop, which was taught little Darija. Both scripts, and verbs with their person."""
    found = meanings(said)
    assert {pair for pair in known if pair in found} == known


@pytest.mark.parametrize("said", ["create a React project called shop", "ouvre le dossier Khdma", "tabla"])
def test_a_name_and_an_unknown_word_get_no_meaning(said: str) -> None:
    assert "work" not in meanings(said) and "without" not in meanings(said)


@given(st.integers(min_value=0, max_value=400))
def test_what_is_said_ahead_never_changes(cut: int) -> None:
    """Whatever part of an answer has been written, what may be said of it is how the whole answer begins."""
    whole = (
        "**First**, look at the list, which is longer than anybody would like it to be on a morning like this one. "
        "Then call Mr. Alaoui. 1. Open `a.txt`. That is all, e.g. for today. And more."
    )
    ahead = complete(whole[:cut])
    assert aloud(whole).startswith(ahead)
    assert len(ahead) <= len(complete(whole))


def test_a_long_first_sentence_is_said_from_its_first_clause_on() -> None:
    text = "The processor is at twelve percent, the memory at sixty-one percent and the disk at seventy percent of its size"
    assert complete(text) == "The processor is at twelve percent,"
    assert (
        complete("It is fine") == "" and complete("It is fine. ") == "" and complete("It is fine. The") == "It is fine."
    )


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("open spotify and turn the volume to 30", ["open app:spotify", "volume set 30"]),
        ("open spotify, volume 30", ["open app:spotify", "volume set 30"]),
        ("open chrome and mute", ["open app:google chrome", "volume mute 0"]),
        ("open spotify then turn it down a bit", ["open app:spotify", "volume change -5"]),
        ("close chrome and turn the sound up", ["stop process:chrome", "volume change 10"]),
        ("next song and turn the volume up", ["media next", "volume change 10"]),
        ("play rock and roll and turn it up", ["play rock and roll", "volume change 10"]),
        ("open spotify and lock my computer", ["open app:spotify", "power lock"]),
        ("turn the volume to 30 and lock the computer", ["volume set 30", "power lock"]),
        ("sedd chrome w 9fel l-pc", ["stop process:chrome", "power lock"]),
        ("play rock and roll", ["play rock and roll"]),
        ("turn it up", ["volume change 10"]),
        ("mute", ["volume mute 0"]),
    ],
)
def test_two_orders_are_two_when_the_second_has_no_verb_of_its_own(said: str, expected: list[str]) -> None:
    """The first one was lost: what NEXUS did was half of what it was told."""
    found = grammar.read(said)
    goals = [
        " ".join(
            [goal.verb.value]
            + ([f"{goal.target.kind.value}:{goal.target.id}"] if goal.target else [])
            + ([goal.text] if goal.text else [])
            + ([f"{goal.minutes:g}"] if goal.minutes is not None else [])
        )
        for goal in found.goals
    ]
    assert (goals, found.unclear) == (expected, ())


def test_the_microphone_is_not_the_sound() -> None:
    assert [goal.verb for goal in grammar.read("mute the microphone").goals] == [Verb.ABOUT]


@pytest.mark.parametrize(
    ("said", "text"),
    [
        ("search my files for rent", "rent"),
        ("search my documents for invoice 2026", "invoice 2026"),
        ("which of my files talks about rent", "rent"),
        ("which file mentions the caution", "caution"),
        ("quel fichier parle du loyer ?", "loyer"),
        ("quel document parle de la caution", "caution"),
        ("cherche dans mes fichiers le loyer", "loyer"),
        ("ina fichier fih lkra", "lkra"),
        ("I'm looking for my rent contract", "rent contract"),
        ("kan9elleb 3la lcontrat dyali", "lcontrat"),
    ],
)
def test_what_to_look_for_in_the_files(said: str, text: str) -> None:
    (goal,) = grammar.read(said).goals
    assert (goal.verb, goal.text) == (Verb.FIND, text)


@pytest.mark.parametrize("said", ["I'm home", "I am home", "ana f YouTube", "je suis sur YouTube"])
def test_saying_where_one_is_opens_nothing(said: str) -> None:
    assert grammar.read(said).goals == ()


@pytest.mark.parametrize(
    "said",
    ["what is an automation", "how does an automation work", "make a folder called Automations", "home automation"],
)
def test_a_word_about_automation_is_not_about_the_ones_of_the_user(said: str) -> None:
    assert not any(goal.text == "automations" and goal.verb is Verb.ABOUT for goal in grammar.read(said).goals)
