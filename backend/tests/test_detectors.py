"""The two small detectors that listen while NEXUS rests, on sound and not on a pretend room."""

from collections.abc import Iterator
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from nexus.voice.claps import Claps, Pair
from nexus.voice.wake import RATE, STEP, WINDOW, Ears, Head, Heard, Listener

# Claps by four people (one of them in front of a laptop), a knock at a door, typing on a laptop and a cough: public
# domain recordings from Freesound (251931, 408601, 425909, 393469, 408590, 424752, 164341), none of which taught it.
SOUNDS = np.load(Path(__file__).parent / "sounds" / "sudden.npz")
PEOPLE = ("laptop", "fast", "kitchen", "studio")


def room(seconds: float, seed: int = 1) -> np.ndarray:
    return np.random.default_rng(seed).normal(0, 12, int(seconds * RATE))


def clapping(person: str, times: int, gap: float = 0.32, loud: float = 0.4) -> np.ndarray:
    """So many claps by one person, in a quiet room. Over 1, they are too loud for the microphone."""
    sound, clap = room(1.5 + times * gap + 1.5), SOUNDS[person].astype(np.float64)
    for n in range(times):
        begin = int((1.5 + n * gap) * RATE)
        sound[begin : begin + len(clap)] += clap * loud * (1 if n % 2 == 0 else 0.7)
    return np.clip(sound, -32768, 32767).astype(np.int16)


def hears(sound: np.ndarray, sensitivity: float = 0.5) -> int:
    claps = Claps(sensitivity)
    return sum(claps.hear(sound[at : at + STEP]) for at in range(0, len(sound), STEP))


@pytest.mark.parametrize("person", PEOPLE)
def test_two_claps_are_heard_near_far_and_too_loud(person: str) -> None:
    """Four strangers. Among 29 of them, in worse rooms, 0.6 heard one pair in four: see `scripts/wake`."""
    heard = [hears(clapping(person, 2, gap, loud)) for gap in (0.22, 0.32, 0.45) for loud in (0.08, 0.4, 3.0)]
    assert max(heard) == 1, "a pair is counted once"
    assert sum(heard) >= 7, heard


@pytest.mark.parametrize("person", PEOPLE)
@pytest.mark.parametrize("times", [1, 3, 4, 7])
def test_one_clap_and_a_rhythm_are_no_call(person: str, times: int) -> None:
    assert hears(clapping(person, times)) == 0


def test_it_says_what_spoke_against_two_claps() -> None:
    """In a trial the user is told, and the flight recorder keeps it for somebody who asks why nothing happened."""
    claps = Claps()
    reasons = set()
    rhythm = clapping(PEOPLE[0], 5)
    for at in range(0, len(rhythm), STEP):
        assert not claps.hear(rhythm[at : at + STEP])
        if claps.missed:
            reasons.add(claps.missed[1])
    assert reasons and reasons <= {"before", "between", "after"}
    pair = Pair(sure=2.0, weaker=1.0, apart=2.0, before=-40.0, between=-40.0, after=-40.0, room=-30.0)
    assert (pair.claps(0.4), pair.against(0.4)) == (True, "")
    against = {"sure": 0.1, "weaker": -2.0, "apart": 25.0, "before": 3.0, "between": 0.0, "after": 0.0, "room": -5.0}
    found = {name: replace(pair, **{name: value}).against(0.4) for name, value in against.items()}
    assert found == {**dict.fromkeys(("sure", "weaker"), "unlike"), **{name: name for name in list(against)[2:]}}


@pytest.mark.parametrize("sound", ["knock", "typing", "cough"])
@pytest.mark.parametrize("loud", [0.1, 0.8])
def test_what_is_as_sudden_as_a_clap_is_no_call(sound: str, loud: float) -> None:
    placed = np.concatenate([room(1), SOUNDS[sound] * loud + room(len(SOUNDS[sound]) / RATE, 2), room(1)])
    assert hears(placed.astype(np.int16)) == 0


# -- the phrases -------------------------------------------------------------------------------------------------


class Script:
    """A head that has made up its mind: one score for every look."""

    names = ("hey_jarvis",)

    def __init__(self, *scores: float) -> None:
        self._scores: Iterator[float] = iter(scores)

    def scores(self, looks: np.ndarray) -> np.ndarray:
        return np.array([[next(self._scores, 0.0)]], np.float32)


def follow(*scores: float) -> list[tuple[int, Heard]]:
    listener = Listener(Ears(), [Script(*scores)], {"hey_jarvis": 0.8}, {"hey_jarvis": 0.2})  # type: ignore[list-item]
    listener.hear(np.zeros(512 - 160, np.int16))  # the last row of a look needs a little of what follows
    found = [(n, listener.hear(np.zeros(STEP, np.int16))) for n in range(len(scores) + 6)]
    return [(n, heard) for n, heard in found if heard]


def test_detectors_that_learned_apart_say_what_they_say_on_average(tmp_path: Path) -> None:
    chance = np.random.default_rng(4)
    sizes = [WINDOW * 96, 8, 4, 2]
    nets = [
        [
            (chance.normal(0, 0.1, (a, b)).astype(np.float32), chance.normal(0, 1, b).astype(np.float32))
            for a, b in pairwise(sizes)
        ]
        for _ in range(3)
    ]
    mean, scale = np.zeros((WINDOW, 96), np.float32), np.ones((WINDOW, 96), np.float32)
    names, looks = ("hey_jarvis", "wake_up_jarvis"), chance.normal(0, 1, (5, WINDOW, 96)).astype(np.float32)
    apart = [Head(names, mean, scale, tuple(net)) for net in nets]
    layers = [
        (np.stack([w for w, _ in layer]), np.stack([b for _, b in layer])[:, None]) for layer in zip(*nets, strict=True)
    ]
    Head(names, mean, scale, tuple(layers)).save(tmp_path / "together.npz")
    together = Head.load(tmp_path / "together.npz").scores(looks)
    assert together.shape == (5, 2)
    assert np.allclose(together, np.mean([head.scores(looks) for head in apart], axis=0), atol=1e-5)


def test_a_clear_phrase_is_heard_at_its_second_look() -> None:
    assert follow(0.1, 0.9, 0.95, 0.9, 0.3) == [(2, Heard("hey_jarvis", 0.95))]


def test_a_phrase_that_only_comes_near_is_reported_as_perhaps_when_it_has_ended() -> None:
    assert follow(0.1, 0.3, 0.4, 0.5, 0.2, 0.0) == [(7, Heard("hey_jarvis", 0.5, sure=False, ago=0.4))], (
        "and by its best score"
    )


def test_a_phrase_that_becomes_clear_in_time_is_not_reported_twice() -> None:
    assert follow(0.1, 0.3, 0.5, 0.9, 0.95, 0.4, 0.3, 0.3, 0.3) == [(4, Heard("hey_jarvis", 0.95))]
    assert follow(0.3, 0.3, 0.4, 0.5, 0.7, 0.9, 0.95, 0.4) == [(6, Heard("hey_jarvis", 0.95))], "0.4 s after it began"


def test_one_high_look_is_a_door_and_not_a_phrase() -> None:
    assert follow(0.0, 0.99, 0.0, 0.0, 0.0, 0.0) == []
