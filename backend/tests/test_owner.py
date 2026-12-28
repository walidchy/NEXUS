"""“Learn my voice”: what is kept of it, where, and that nothing of it stays when it is forgotten."""

import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from nexus.application.bus import Bus
from nexus.infrastructure.downloads import PACKS, PARTS, Downloads
from nexus.infrastructure.sound import RATE
from nexus.voice.engine import addressed
from nexus.voice.owner import PACK, PART, SENTENCES, Owner


def voice(place: int, wobble: float = 0.0) -> np.ndarray:
    """Two seconds that stand for a voice: the pretend network tells them apart by their first number."""
    sound = np.zeros(2 * RATE, np.float32)
    sound[0], sound[1] = place, wobble
    return sound


@pytest.fixture
def owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Owner:
    downloads = Downloads(tmp_path / "models", Bus())
    downloads.path(PART).parent.mkdir(parents=True)
    downloads.path(PART).touch()

    def numbers(self: Owner, sound: np.ndarray) -> np.ndarray:
        found = np.zeros(8, np.float32)
        found[int(sound[0])], found[7] = 1.0, sound[1]
        return np.asarray(found / np.linalg.norm(found), np.float32)

    monkeypatch.setattr(Owner, "numbers", numbers)
    return Owner(downloads)


def learned(owner: Owner, place: int = 1) -> None:
    prints: list[Any] = []
    for wobble in (0.1, -0.1, 0.2):
        found, problem = owner.study(voice(place, wobble), True, prints)
        assert found is not None and problem == ""
        prints.append(found)
    owner.keep(prints)


def test_nobody_is_known_until_somebody_asks_for_it(owner: Owner) -> None:
    assert not owner.known
    assert owner.alike(voice(1)) is None, "and so nothing changes in how a call is heard"


def test_three_sentences_tell_a_voice_from_another_also_after_a_restart(owner: Owner) -> None:
    learned(owner)
    again = Owner(owner._downloads)
    for one in (owner, again):
        assert one.known
        assert (one.alike(voice(1)) or 0) > 0.9
        assert (one.alike(voice(2)) or 0) < 0.1


def test_numbers_are_kept_and_no_sound(owner: Owner) -> None:
    learned(owner)
    kept = json.loads(owner._file.read_text(encoding="utf-8"))
    assert set(kept) == {"part", "made", "numbers"}
    assert len(kept["numbers"]) == 8
    assert owner._file.stat().st_size < 10_000


def test_forgetting_leaves_nothing_on_the_disk(owner: Owner, tmp_path: Path) -> None:
    learned(owner)
    told: list[bool] = []
    owner.changed = told.append
    owner.forget()
    owner.forget()
    assert not owner.known and owner.alike(voice(1)) is None
    assert not list(tmp_path.glob("voice-print*"))
    assert told == [False], "told once"


def test_what_is_no_whole_sentence_or_another_voice_is_said_again(owner: Owner) -> None:
    assert owner.study(voice(1)[: RATE // 2], True, [])[1].startswith("That was very short")
    assert owner.study(voice(1), False, [])[1].startswith("That did not sound like the sentence")
    first, _ = owner.study(voice(1), True, [])
    assert first is not None
    assert owner.study(voice(2), True, [first])[1].startswith("That sounded like another voice")


@pytest.mark.parametrize("text", ["", "{", '{"part": "another", "numbers": [1]}', '{"numbers": "x"}'])
def test_a_print_that_cannot_be_read_is_nobody(owner: Owner, text: str) -> None:
    owner._file.write_text(text, encoding="utf-8")
    assert not Owner(owner._downloads).known


def test_every_sentence_to_read_aloud_holds_a_call() -> None:
    """So the voice is known from what it will say later, and a television beside it is not taken for the reader."""
    for sentences in SENTENCES.values():
        assert len(sentences) == 3
        assert all(addressed(sentence).name == "yes" for sentence in sentences)


async def test_the_network_is_fetched_once_and_a_failure_is_said(tmp_path: Path) -> None:
    refuses = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    owner = Owner(Downloads(tmp_path / "models", Bus(), refuses))
    assert "Check the connection" in str(await owner.get())
    path = owner._downloads.path(PART)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    assert await owner.get() is None
    assert PACKS[PACK].kind == "ears" and PARTS[PART].bytes < 50e6
