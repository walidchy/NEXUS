"""Replies exist in all three languages and never miss a value."""

import re
from pathlib import Path

import pytest

from nexus.application.say import PHRASES, closed, delay, say
from nexus.domain.language.types import Language

SOURCES = "\n".join(path.read_text(encoding="utf-8") for path in (Path(__file__).parents[1] / "nexus").rglob("*.py"))


@pytest.mark.parametrize("key", PHRASES)
def test_the_three_versions_use_the_same_values(key: str) -> None:
    fields = [set(re.findall(r"\{(\w+)\}", version)) for version in PHRASES[key]]
    assert fields[0] == fields[1] == fields[2]
    assert all(version.strip() for version in PHRASES[key])


def test_every_fact_a_tool_can_state_has_a_sentence() -> None:
    used = set(re.findall(r"key=\"((?:fact|cause)\.[\w.]+)\"", SOURCES)) | set(
        re.findall(r"\"key\": \"((?:fact|cause)\.[\w.]+)\"", SOURCES)
    )
    assert used
    assert used <= PHRASES.keys()


def test_every_tool_has_a_title() -> None:
    from nexus.tools import build_registry

    names = {tool["name"] for tool in build_registry().describe()} - {"desktop.window"}
    assert names <= PHRASES.keys()


@pytest.mark.parametrize(("minutes", "text"), [(20, "20 min"), (90, "1 h 30 min"), (0.5, "30 s"), (60, "1 h")])
def test_delays(minutes: float, text: str) -> None:
    assert delay(minutes, Language.ENGLISH) == text


def test_reply_in_darija() -> None:
    assert say("done", Language.DARIJA, facts="Redis khddam.") == "Safi. Redis khddam."


@pytest.mark.parametrize(
    ("reason", "sentence"),
    [
        ("This folder is outside the places you gave NEXUS.", "This folder is outside the places you gave NEXUS."),
        ("The port is taken", "The port is taken."),
        ("Is it plugged in?", "Is it plugged in?"),
        ("  ", ""),
    ],
)
def test_a_reason_ends_once(reason: str, sentence: str) -> None:
    assert closed(reason) == sentence
