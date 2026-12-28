"""A question or a request, told by its form from what people say to each other."""

import pytest

from nexus.domain.language.request import said_to_an_assistant


@pytest.mark.parametrize(
    "sentence",
    [
        "And what about tomorrow?",
        "Make it shorter.",
        "OK, now translate it into French.",
        "why?",
        "No, make it blue.",
        "And now in French, please.",
        "En deux mots.",
        "Tell me more about that.",
        "Can you do that again",
        "I want you to write it in a file.",
        "Et en français ?",
        "Explique-moi ça plus simplement.",
        "Traduisez cette phrase.",
        "Où est-ce que je peux le trouver",
        "Je voudrais savoir combien ça coûte.",
        "Peux-tu l'envoyer",
        "Merci. Et maintenant, dis-moi une blague.",
    ],
)
def test_said_to_an_assistant(sentence: str) -> None:
    assert said_to_an_assistant(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "",
        "Yeah.",
        "Thank you.",
        "Oh my god.",
        "Look at that.",
        "Put it on the table.",
        "Come here.",
        "I told her we would come on Sunday.",
        "The project was updated.",
        "We are leaving at five.",
        "Merci.",
        "Non, pas maintenant.",
        "Il fait beau aujourd'hui.",
        "On va manger.",
        "Bonne nuit maman.",
    ],
)
def test_said_to_somebody_else(sentence: str) -> None:
    assert not said_to_an_assistant(sentence)
