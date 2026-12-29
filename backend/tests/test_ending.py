"""Whether somebody who fell silent has finished: by the sound of it, and by the words."""

from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from nexus.voice.ending import AT_ONCE, MODEL, Ending, hangs, mended, patience, picture, without_done
from nexus.voice.engine import Addressed, addressed


def melody() -> np.ndarray:
    """A sound that is a formula, so that its picture can be compared with the one another program made of it."""
    t = np.arange(int(16_000 * 3.2)) / 16_000
    tone = 0.3 * np.sin(2 * np.pi * (180 * t + 60 * t**2)) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    return (tone + 0.05 * np.sin(2 * np.pi * 2900 * t)).astype(np.float32)


def test_the_picture_of_a_sound_is_the_one_the_network_was_trained_with() -> None:
    """The numbers come from the feature extractor of Whisper itself, in the library `transformers`."""
    made = picture(melody())
    assert (made.shape, made.dtype) == ((1, 80, 800), np.float32)
    for band, frame, value in ((0, 700, -0.1513), (5, 600, 0.7142), (20, 650, 0.0675), (79, 799, -0.1513)):
        assert made[0, band, frame] == pytest.approx(value, abs=2e-4)


def test_only_the_last_eight_seconds_count() -> None:
    long = np.concatenate(
        [np.random.default_rng(0).normal(0, 0.2, 16_000 * 5).astype(np.float32), np.tile(melody(), 3)]
    )
    assert np.array_equal(picture(long), picture(long[-8 * 16_000 :]))


def test_the_network_is_part_of_the_program_and_leaves_the_memory_again() -> None:
    ending = Ending()
    assert not ending.loaded
    chance = ending.chance(melody())
    assert chance is not None and chance == pytest.approx(0.0164, abs=0.02), "a tone is no sentence that ended"
    assert ending.loaded
    ending.close()
    assert not ending.loaded
    assert (MODEL.parent / "ending.LICENSE").is_file(), "its licence travels with it"


def test_without_the_network_the_words_decide(tmp_path: Path) -> None:
    assert Ending(tmp_path / "nothing.onnx").chance(melody()) is None
    assert patience(None, "open Chrome", True) < patience(None, "the red one", False)


@pytest.mark.parametrize(
    ("text", "asks"),
    [
        ("open Chrome and", "yes"),
        ("send it to my", "yes"),
        ("ouvre le projet et", "yes"),
        ("parce que", "yes"),
        ("7ell liya wa7ed lprojet dyal", "yes"),
        ("حل ليا المشروع ديال", "yes"),
        ("open the project,", "yes"),
        ("I want...", "yes"),
        ("turn it on", "perhaps"),
        ("go to", "perhaps"),
        ("open Chrome", "no"),
        ("what time is it?", "no"),
        ("قول ليا شحال فالساعة", "no"),
        ("", "no"),
    ],
)
def test_a_last_word_may_ask_for_another_one(text: str, asks: str) -> None:
    assert hangs(text) == asks


@pytest.mark.parametrize(
    ("heard", "whole"),
    [
        ("Create a folder. Called Work on my desktop.", "Create a folder called Work on my desktop."),
        ("Play. Bohemian Rhapsody.", "Play Bohemian Rhapsody."),
        ("Hello. Create a folder. Named Tea.", "Hello. Create a folder named Tea."),
        ("Open Chrome. Close Spotify.", "Open Chrome. Close Spotify."),
        ("Create a folder.", "Create a folder."),
        ("What time is it?", "What time is it?"),
        ("", ""),
    ],
)
def test_a_pause_in_the_middle_of_an_order_is_no_full_stop(heard: str, whole: str) -> None:
    assert mended(heard, lambda text: text in {"Create a folder.", "Play."}) == whole


def test_the_less_a_sentence_sounds_finished_the_longer_nexus_waits() -> None:
    waits = [
        patience(0.95, "open Chrome", True),
        patience(0.6, "tell me a story", False),
        patience(0.1, "tell me a story", False),
        patience(0.95, "tell me a story and", False),
    ]
    assert all(short < long for short, long in pairwise(waits))
    assert patience(0.95, "create a folder", False, begun=True) == waits[-1], "however finished it sounds"
    assert waits[0] >= 0.7, "nobody is answered in the middle of a breath"
    assert waits[-1] <= 3.0, "and nobody waits for ever"


@pytest.mark.parametrize(
    ("text", "order", "done"),
    [
        ("open Chrome, safi", "open Chrome", True),
        ("حل ليا يوتوب صافي", "حل ليا يوتوب", True),
        ("7ell liya YouTube safi.", "7ell liya YouTube", True),
        ("safi", "safi", False),
        ("safi chokran", "safi chokran", False),
        ("is it safe", "is it safe", False),
    ],
)
def test_safi_ends_a_sentence_and_is_no_part_of_it(text: str, order: str, done: bool) -> None:
    assert without_done(text) == (order, done)
    if done:
        assert patience(0.0, text, False) == AT_ONCE


@pytest.mark.parametrize(
    ("heard", "found"),
    [
        ("Hey Jarvis, open Chrome.", Addressed("open Chrome", "yes")),
        ("Open Chrome, Jarvis.", Addressed("Open Chrome", "yes", last=True)),
        ("Stop, Jarvis!", Addressed("Stop", "yes", last=True)),
        ("What time is it in Rabat, Jarvis?", Addressed("What time is it in Rabat", "yes", last=True)),
        ("Can you please, Jarvis, open Chrome?", Addressed("Can you please open Chrome", "yes")),
        ("I will come tomorrow. Hey Jarvis, open Chrome.", Addressed("open Chrome", "yes")),
        ("I will come tomorrow hey Jarvis open Chrome", Addressed("open Chrome", "yes")),
        ("قول ليا شحال فالساعة جارفيس", Addressed("قول ليا شحال فالساعة", "yes", last=True)),
        ("Wake up, Jarvis.", Addressed("", "yes", last=True)),
        ("Hey Jarvis.", Addressed("", "yes", last=True)),
        ("Yesterday I saw Jarvis on television", Addressed("", "no")),
        ("I would like a new Lexus", Addressed("", "no")),
        ("Which service is using port 3000?", Addressed("", "no")),
    ],
)
def test_its_name_is_found_wherever_it_stands(heard: str, found: Addressed) -> None:
    assert addressed(heard) == found
