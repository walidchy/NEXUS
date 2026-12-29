"""The failures from Walid's bug report, and many natural-language variations around them.

Each case is a whole short conversation: a list of (what is said, what NEXUS should make of it). The context of
one turn carries to the next, so "go there" and "now start it" are tested the way they are really used.
"""

import dataclasses

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language import Grammar
from nexus.domain.language.names import Named
from nexus.domain.language.things import Catalogue, Context
from nexus.domain.language.types import Kind, Target


def _project(id: str, name: str, *aliases: str) -> Named:
    return Named.of(Kind.PROJECT, id, name, aliases)


def _app(name: str, *aliases: str) -> Named:
    return Named.of(Kind.APP, name.casefold(), name, aliases)


CATALOGUE = Catalogue(
    projects=(
        _project("sentinel-ai", "Sentinel AI"),
        _project("devbrain-ai", "DevBrain-AI"),
        _project("canzi", "Canzi", "the shop"),
    ),
    apps=(
        _app("Google Chrome", "chrome"),
        _app("Firefox"),
        _app("Visual Studio Code", "vs code", "vscode"),
        _app("Calculator"),
        _app("WhatsApp"),
        _app("Spotify"),
    ),
    roles={"sentinel-ai": frozenset({"backend", "frontend"})},
    browsers=frozenset({"google chrome", "firefox"}),
    current="sentinel-ai",
)


def _sig(goal) -> str:
    out = goal.verb.value
    if goal.target:
        out += f" {goal.target.kind.value}:{goal.target.id}"
    return out


def _run(turns: list[tuple[str, str]]) -> None:
    """Play a conversation turn by turn, carrying what was said from one turn to the next."""
    recent: tuple[Target, ...] = ()
    last: tuple = ()
    for said, expected in turns:
        grammar = Grammar(dataclasses.replace(CATALOGUE, context=Context(recent=recent, last=last)))
        reading = grammar.read(said)
        got = " + ".join(_sig(goal) for goal in reading.goals)
        if not reading.goals:
            got = " + ".join(f"?{item.reason}" for item in reading.unclear) or "(nothing)"
        assert got == expected, f"{said!r}: got {got!r}, not {expected!r}"
        fresh = [goal.target for goal in reversed(reading.goals) if goal.target]
        fresh += [goal.using for goal in reversed(reading.goals) if goal.using]
        fresh += [item.options[0] for item in reading.unclear if item.reason in {"bare", "ambiguous"} and item.options]
        if fresh or reading.goals:
            recent = tuple(dict.fromkeys(fresh + list(recent)))[:8]
            last = tuple(reading.goals) or last


# -- the exact sentences from the bug report ----------------------------------------------------

REPORTED = [
    ("Open Chrome", "open app:google chrome"),
    ("Bro, go to Chrome for me", "open app:google chrome"),
    ("I told you that I want you to go to Chrome", "open app:google chrome"),
    ("I told you I want you to open Chrome", "open app:google chrome"),
    ("Open Visual Studio Code", "open app:visual studio code"),
    ("Open Calculator", "open app:calculator"),
    ("Can you use Qwen?", "about"),
    ("Bro, can't you use Quinn", "about"),
    ("What is consuming my RAM?", "report machine:memory"),
    ("Increase the volume", "volume"),
    ("Find my Sentinel AI project", "find project:sentinel-ai"),
    ("Good morning Jarvis, open Chrome", "open app:google chrome"),
    ("Good morning", "greet"),
    ("turn off the music", "media"),
    # “Cancel the meeting” is not “cancel”.
    ("cancel", "cancel"),
    ("cancel the meeting tomorrow", "?no_target"),
]


@pytest.mark.parametrize(("said", "expected"), REPORTED, ids=[s for s, _ in REPORTED])
def test_the_reported_failures(said: str, expected: str) -> None:
    _run([(said, expected)])


# -- a bare name, and a question answered from real status --------------------------------------


def test_a_bare_website_opens() -> None:
    _run([("YouTube", "open site:youtube")])


def test_open_and_search_is_one_page() -> None:
    _run([("Open YouTube and search for Python tutorials", "search site:youtube")])


# -- context across turns ----------------------------------------------------------------------


def test_go_there_uses_the_last_place() -> None:
    _run([("YouTube", "open site:youtube"), ("Go there and search for Python", "search site:youtube")])


def test_now_start_it_uses_the_last_project() -> None:
    _run([("Open my Sentinel project", "open project:sentinel-ai"), ("Now start it", "start project:sentinel-ai")])


def test_a_correction_replaces_the_first_name() -> None:
    _run([("YouTube", "open site:youtube"), ("no, Firefox", "open app:firefox")])


# -- the same intents in French ----------------------------------------------------------------

FRENCH = [
    ("ouvre Chrome", "open app:google chrome"),
    ("peux-tu ouvrir Spotify s'il te plaît", "open app:spotify"),
    ("monte le volume", "volume"),
    ("baisse un peu le son", "volume"),
    ("cherche des chats sur YouTube", "search site:youtube"),
    ("ouvre mon projet Sentinel", "open project:sentinel-ai"),
    ("ferme Chrome", "stop process:chrome"),
    # Redis is a service before it is French for "say again".
    ("est-ce que Redis tourne ?", "check service:redis"),
    ("rappelle-moi dans une heure et demie", "remind"),
    ("bonjour Jarvis, ouvre Chrome", "open app:google chrome"),
    ("éteins la musique", "media"),
]


@pytest.mark.parametrize(("said", "expected"), FRENCH, ids=[s for s, _ in FRENCH])
def test_in_french(said: str, expected: str) -> None:
    _run([(said, expected)])


# -- the same intents in Moroccan Darija, Latin letters ----------------------------------------

DARIJA = [
    ("7ell liya Chrome", "open app:google chrome"),
    ("bghitek t7ell YouTube", "open site:youtube"),
    ("sir l YouTube", "open site:youtube"),
    ("zid f sout", "volume"),
    ("n9es sout chwiya", "volume"),
    ("sedd Chrome", "stop process:chrome"),
    ("wach t9der t7ell WhatsApp", "open app:whatsapp"),
    ("9elleb liya 3la Python f YouTube", "search site:youtube"),
    ("wejjed Sentinel AI", "prepare project:sentinel-ai"),
    ("chno kayakol f RAM", "report machine:memory"),
    ("wach redis khddam", "check service:redis"),
    # The verb of "let me hear" is also the verb of "do you hear me".
    ("wach katsme3ni", "about"),
    # What plays is stopped. The sound of the computer is left as it is.
    ("7bes l-musique", "media"),
    ("tfi l-musique", "media"),
    ("sedd lmusique", "media"),
    ("ch3el l-musique", "volume"),
    # A greeting is no part of the order.
    ("salam, 7ell Chrome", "open app:google chrome"),
    ("salam 3likom 7ell Chrome", "open app:google chrome"),
    ("sba7 lkhir", "greet"),
    ("7bes sout", "volume"),
    ("tbark llah 3lik", "greet"),
    ("fekkerni mn b3d sa3a bach nsali", "remind"),
    ("fekkerni mn b3d khamsa d9ay9", "remind"),
]


@pytest.mark.parametrize(("said", "expected"), DARIJA, ids=[s for s, _ in DARIJA])
def test_in_darija(said: str, expected: str) -> None:
    _run([(said, expected)])


# -- Moroccan Darija written in Arabic letters -------------------------------------------------

ARABIC = [
    ("فتح لي يوتيوب", "open site:youtube"),
    ("حل ليا كروم", "open app:google chrome"),
    ("زيد الصوت", "volume"),
    ("نقص الصوت شوية", "volume"),
    ("سد كروم", "stop process:chrome"),
    ("شنو كياكل الرام", "report machine:memory"),
    ("حبس الموسيقى", "media"),
    ("طفي الموسيقى", "media"),
    ("السلام عليكم حل كروم", "open app:google chrome"),
    ("صباح الخير جارفيس، حل كروم", "open app:google chrome"),
    ("السلام عليكم", "greet"),
    ("واش ريديس خدام", "check service:redis"),
    ("فكرني من بعد نص ساعة", "remind"),
]


@pytest.mark.parametrize(("said", "expected"), ARABIC, ids=range(len(ARABIC)))
def test_in_arabic_letters(said: str, expected: str) -> None:
    _run([(said, expected)])


@pytest.mark.parametrize(
    ("said", "begun"),
    [
        ("Create a folder.", True),
        ("open", True),
        ("play", True),
        ("rappelle-moi", True),
        ("sayeb dossier", True),
        ("create a folder called Work", False),
        ("open Chrome", False),
        ("tell me a story", False),
        ("the red one", False),
        ("stop", False),
        ("", False),
    ],
)
def test_an_order_that_does_not_say_what_it_is_about_is_only_begun(nexus: Nexus, said: str, begun: bool) -> None:
    assert nexus.operator.begun(said) is begun
