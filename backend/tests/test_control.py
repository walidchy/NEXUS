import asyncio
import time

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.control import SHORTCUTS, read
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


async def test_without_a_window_to_type_in_it_says_so(nexus: Nexus, hands: FakeHands) -> None:
    hands.open.clear()
    reply = await nexus.operator.submit("tape « bonjour » dans le champ Nom")
    assert "No application window is open" in reply.message["text"]
