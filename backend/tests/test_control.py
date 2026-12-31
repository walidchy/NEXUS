import asyncio
import time

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.control import SHORTCUTS, in_a_program, read
from nexus.infrastructure.hands.base import Control
from tests.desk import Desk
from tests.fakes import FakeHands


@pytest.mark.parametrize(
    ("say", "motion", "text", "field"),
    [
        ("click Save", "click", "Save", ""),
        ("click on the Sign in button", "click", "Sign in button", ""),
        ("clique sur « Enregistrer »", "click", "Enregistrer", ""),
        ("type hello world", "type", "hello world", ""),
        ('type "tea and coffee" in the search box', "type", "tea and coffee", "search"),
        ("écris bonjour dans le champ sujet", "type", "bonjour", "sujet"),
        ("press enter", "press", "enter", ""),
        ("press ctrl s", "press", "ctrl+s", ""),
        ("appuie sur entrée", "press", "enter", ""),
        ("switch to Chrome", "focus", "Chrome", ""),
        ("minimise", "minimise", "", ""),
        ("close this window", "close", "", ""),
        ("read this window", "read", "", ""),
        ("go back", "press", "alt+left", ""),
        ("go back to the previous page", "press", "alt+left", ""),
        ("page précédente", "press", "alt+left", ""),
        ("rje3 lour", "press", "alt+left", ""),
        ("رجع اللور", "press", "alt+left", ""),
        ("go forward", "press", "alt+right", ""),
        ("refresh the page", "press", "f5", ""),
        ("actualise la page", "press", "f5", ""),
        ("open a new tab", "press", "ctrl+t", ""),
        ("ouvre un nouvel onglet", "press", "ctrl+t", ""),
        ("حل ليا تاب جديدة", "press", "ctrl+t", ""),
        ("next tab", "press", "ctrl+tab", ""),
        ("go back to the previous tab", "press", "ctrl+shift+tab", ""),
        ("go back to Chrome", "focus", "Chrome", ""),
        ("رجع لكروم", "focus", "كروم", ""),
    ],
)
def test_orders(say: str, motion: str, text: str, field: str) -> None:
    order = read(say)
    assert order is not None
    assert (order.motion, order.text, order.field) == (motion, text, field)


@pytest.mark.parametrize(
    ("say", "amount"), [("scroll down", 1), ("scroll up", -1), ("descends d'une page", 3), ("tle3 l lfo9", -1)]
)
def test_scrolling(say: str, amount: int) -> None:
    order = read(say)
    assert order is not None
    assert order.amount == amount


@pytest.mark.parametrize(
    "say",
    [
        *("open Chrome", "close Chrome", "what is a click", "prepare Canzi", "back", "go to the page about cats", ""),
        # A program is no field of the window in front.
        *("écris « Réunion à 14h » dans le bloc-notes", 'type "milk" in Notepad and save it on my desktop'),
    ],
)
def test_other_sentences_are_left_alone(say: str) -> None:
    assert read(say) is None


@pytest.mark.parametrize(
    ("say", "both"),
    [
        ("7 in calculator", ("7", "calculator")),
        ("Sign in on Google Chrome", ("Sign in", "Google Chrome")),
        ("7 dans la calculatrice", ("7", "calculatrice")),
        *((said, None) for said in ("the first video on the page", "Sign in", "Start in the game", "in calculator")),
    ],
)
def test_what_is_a_program_and_what_belongs_to_the_name(say: str, both: tuple[str, str] | None) -> None:
    assert in_a_program(say) == both


def test_no_shortcut_closes_a_program_or_leaves_the_desktop() -> None:
    assert not SHORTCUTS & {"alt+f4", "ctrl+w", "ctrl+q", "ctrl+alt+delete", "win+r", "win+l", "ctrl+shift+esc"}
    order = read("press alt f4")
    assert order is None or order.motion == "click"


async def test_the_stop_key_ends_what_is_being_typed(
    nexus: Nexus, hands: FakeHands, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is typed in a thread, which nobody can end from outside. So the thread looks whether it is still wanted."""
    typed: list[str] = []

    def write(window: int, text: str, control: object) -> None:
        for letter in text:
            if hands.interrupted():
                return
            typed.append(letter)
            time.sleep(0.01)

    monkeypatch.setattr(hands, "write", write)
    nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    await nexus.operator.submit(f'type "{"x" * 300}" in the subject field')
    async with asyncio.timeout(5):
        while not typed:
            await asyncio.sleep(0.01)
    await nexus.runner.stop_everything()
    await nexus.operator.wait()
    there = len(typed)
    await asyncio.sleep(0.1)
    assert there < 100 and len(typed) <= there + 1


@pytest.mark.parametrize(
    "say",
    [
        "In Notepad, write a shopping list and save it on my desktop",
        "In Notepad, type: meeting at 5 with Karim",
        "Dans le bloc-notes, écris les jours de la semaine et enregistre-les sur le bureau",
        "Écris « Réunion à 14h » dans Notepad et enregistre-le",
    ],
)
async def test_what_is_to_be_written_in_a_program_is_for_a_model(desk: Desk, say: str) -> None:
    """The first of these was answered with “What should I do with In Notepad, write a shopping list …?”"""
    desk.plays("A model has read it.")
    _, answer = await desk.ask(say)
    assert answer == "A model has read it."


@pytest.mark.parametrize(
    ("say", "opened"), [("In Chrome, open YouTube", "youtube"), ("sur le bureau, crée un dossier Travail", "Desktop")]
)
async def test_a_place_and_a_plain_order_need_none(desk: Desk, say: str, opened: str) -> None:
    await desk.ask(say)
    assert desk.model.asked == [] and any(opened in what for what in desk.host.opened)


@pytest.mark.parametrize(
    "say",
    [
        *(
            "press the green card",
            "click on the second video",
            "click the first result",
            "type hello in the search box",
        ),
        *("type hello in the comment field", "type hello in Reply", "écris bonjour dans le champ Nom"),
        # A window goes by its name, and none is called “the first one”.
        *("go back to the first one", "reviens à la première"),
    ],
)
async def test_what_the_window_does_not_call_so_is_for_a_model_that_looks(desk: Desk, say: str) -> None:
    """“I see nothing called “green card” in this window”, to somebody who had it in front of them. Found on Windows with the
    whole program: a model that could see was there, and was not asked."""
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    desk.model.needs_help = False  # type: ignore[misc]
    desk.plays("It is in the cart.")
    _, answer = await desk.ask(say)
    assert answer == "It is in the cart." and desk.hands.done == []


@pytest.mark.parametrize(
    ("say", "does"),
    [
        ("click Save draft", ("press", "Save draft")),
        # It typed “hello in Subject”.
        ("type hello in Subject", ("write", "hello")),
        ("type hello in the subject field", ("write", "hello")),
        ("type “I live in Rabat”", ("write", "I live in Rabat")),
        ("type hello there", ("write", "hello there")),
        ("go back to Chrome", ("focus", "8")),
    ],
)
async def test_what_the_window_does_call_so_is_done_at_once(desk: Desk, say: str, does: tuple[str, str]) -> None:
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    desk.model.needs_help = False  # type: ignore[misc]
    await desk.ask(say)
    assert desk.hands.done == [does] and desk.model.asked == []


async def test_without_such_a_model_the_words_are_typed_as_they_were_said(desk: Desk) -> None:
    """There is no field called “Rabat” in this window."""
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    await desk.ask("type I live in Rabat")
    await desk.ask("type hello in Subject")
    assert desk.hands.done == [("write", "I live in Rabat"), ("write", "hello")] and desk.model.asked == []


async def test_a_small_model_is_not_sent_looking(desk: Desk) -> None:
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    _, answer = await desk.ask("press the green card")
    assert "nothing called “green card”" in answer and desk.model.asked == []


@pytest.mark.parametrize(
    ("say", "window", "what"),
    [
        ("press Save draft in Chrome", 8, {"name": "Save draft"}),
        ("clique sur « Save draft » dans Google Chrome", 8, {"name": "Save draft"}),
        ("press enter in Chrome", 8, {"keys": "enter"}),
        ("press Save draft", 7, {"name": "Save draft"}),
        # A button in front that is called so as a whole is the one that is meant.
        ("press Keep in Chrome", 7, {"name": "Keep in Chrome"}),
    ],
)
async def test_a_program_that_is_named_is_the_one_that_is_meant(
    desk: Desk, say: str, window: int, what: dict[str, str]
) -> None:
    """“Press 7 in calculator” was looked for as the name of one button."""
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    desk.hands.items.append(Control(5, "Keep in Chrome", "button", left=10, top=70, width=90, height=20))
    plan, _ = await desk.ask(say)
    assert plan is not None
    assert plan.steps[0].params.items() >= {"window": window, **what}.items()


async def test_a_program_that_is_not_open_is_not_worked_in(desk: Desk) -> None:
    desk.nexus.settings.update({"desktop_control": True, "trust": "full", "trust_chosen": True})
    _, answer = await desk.ask("press 7 in calculator")
    assert "calculator" in answer and desk.hands.done == []


async def test_without_a_window_to_type_in_it_says_so(nexus: Nexus, hands: FakeHands) -> None:
    hands.open.clear()
    reply = await nexus.operator.submit("tape « bonjour » dans le champ Nom")
    assert "No application window is open" in reply.message["text"]
