"""Its own voice out of its microphone, in measured rooms with a loudspeaker that distorts and two clocks (`tests/air.py`)."""

from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

from nexus.infrastructure.sound import BLOCK, RATE, Wave
from nexus.voice.echo import Echo, Lateness, Played
from nexus.voice.wake import Ears, Listener, heads
from tests.air import ROOMS, SmallLoudspeaker, loudness, other_clock, response, through

# A sentence in the voice NEXUS speaks with, and a few words in another one. Both are made by its own speech model.
VOICES = {
    name: sound.astype(np.float32) / 32768
    for name, sound in np.load(Path(__file__).parent / "sounds" / "voices.npz").items()
}
LOUD = 0.045  # how loud the voice of NEXUS is in its microphone, and a person at arm's length


def spoken(seconds: float) -> Wave:
    """NEXUS talks without a pause."""
    return np.resize(VOICES["nexus"], int(seconds * RATE)) * 0.9


def comes_back(played: Wave, room: str, late: float = 0.13, apart: float = 90.0, seed: int = 1) -> Wave:
    heard = through(other_clock(SmallLoudspeaker(seed)(played), apart), response(room, "laptop"))
    heard = np.concatenate([np.zeros(int(late * RATE), np.float32), heard])[: len(played)]
    return np.pad(heard, (0, len(played) - len(heard))) / loudness(heard) * LOUD


def says(what: str, room: str, at: float, long: int, louder: float = 1.0) -> Wave:
    said = through(VOICES[what] / loudness(VOICES[what]) * LOUD * louder, response(room, "person"))
    whole, begin = np.zeros(long, np.float32), int(at * RATE)
    whole[begin : begin + len(said)] = said[: long - begin]
    return whole


def stumbles(voice: Wave, at: float, waits: float) -> tuple[Wave, list[Wave]]:
    """A sound card that has to wait for its next piece, as on a busy computer: what is in the air then, and what was
    handed over from one block of the microphone to the next. That goes in pieces of 20 ms."""
    begin, hole, piece = int(at * RATE), int(waits * RATE), RATE // 50
    air = np.concatenate([voice[:begin], np.zeros(hole, np.float32), voice[begin:]])[: len(voice)]
    ends = np.arange(BLOCK, len(voice) + 1, BLOCK)
    upto = np.where(ends <= begin, ends, np.maximum(begin, ends - hole)) // piece * piece
    return air, [voice[a:b] for a, b in pairwise([0, *upto.tolist()])]


class Heard:
    def __init__(self, played: Wave, heard: Wave, echo: Echo | None = None, given: list[Wave] | None = None) -> None:
        self.echo, hum = echo or Echo(), np.random.default_rng(3).normal(0, 0.0007, len(heard))
        blocks = np.round(np.clip(heard + hum, -1, 1) * 32767).astype(np.int16)[: len(heard) // BLOCK * BLOCK]
        given = given or [played[at : at + BLOCK] for at in range(0, len(blocks), BLOCK)]
        left = [
            self.echo.clean(blocks[at : at + BLOCK], far)
            for at, far in zip(range(0, len(blocks), BLOCK), given, strict=False)
        ]
        self.before = blocks.astype(np.float32) / 32768
        self.left = np.concatenate([one.sound for one in left]).astype(np.float32) / 32768
        self.other = np.array([one.other for one in left])

    def quieter(self, since: float) -> float:
        """By how many decibels, from this second on."""
        begin = int(since * RATE)
        return float(10 * np.log10((self.before[begin:] ** 2).mean() / (self.left[begin:] ** 2).mean()))


def test_what_was_played_can_be_read_between_its_samples() -> None:
    played, time = Played(), np.arange(20_000) / RATE
    for begin in range(0, 20_000, 700):
        played.add(np.asarray(np.sin(2 * np.pi * 900 * time[begin : begin + 700]), np.float32))
    wanted = np.sin(2 * np.pi * 900 * (np.arange(500) + 12_345.37) / RATE)
    assert float(np.abs(played.read(12_345.37, 500) - wanted).max()) < 0.03
    assert not played.read(played.end + 100.0, 50).any(), "what was not played yet is silence"


@pytest.mark.parametrize("late", [0.03, 0.21, 0.64])
def test_it_finds_how_late_its_voice_comes_back(late: float) -> None:
    voice, played, found = spoken(2.0), Played(), Lateness()
    back = comes_back(voice, "office", late, apart=0)
    answers = []
    for at in range(0, len(voice) - BLOCK, BLOCK):
        played.add(voice[at : at + BLOCK])
        found.hear(back[at : at + BLOCK])
        answers.append(found.look(played, played.end))
    samples, sure = answers[-1] or (0, 0.0)
    assert abs(samples / RATE - late) < 0.02, "the loudspeaker itself takes a moment too"
    assert sure > 40


@pytest.mark.parametrize("room", ROOMS)
def test_its_own_voice_is_taken_away_and_is_never_somebody_else(room: str) -> None:
    voice = spoken(20.0)
    heard = Heard(voice, comes_back(voice, room))
    assert heard.quieter(since=3.0) > 22
    assert heard.other[: int(1.5 * RATE / BLOCK)].max() < 0.9, "not in the first moments either, when nothing is known"
    assert heard.other.max() < 0.9


@pytest.mark.parametrize("room", ROOMS)
@pytest.mark.parametrize("what", ["stop", "7bess", "safi", "hey_jarvis"])
def test_a_word_over_its_voice_is_noticed_before_it_is_over(room: str, what: str) -> None:
    voice, at = spoken(9.0), 6.0
    heard = Heard(voice, comes_back(voice, room) + says(what, room, at, len(voice)))
    begin = int(at * RATE / BLOCK)
    assert heard.other[:begin].max() < 0.9
    noticed = np.flatnonzero(heard.other[begin:] > 0.9)
    assert len(noticed), "nobody heard it"
    assert (noticed[0] + 1) * BLOCK / RATE < 0.6


def test_the_name_is_heard_over_a_voice_that_is_as_loud() -> None:
    names = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
    heard = 0
    for index, room in enumerate(ROOMS):
        voice = spoken(9.0)
        both = comes_back(voice, room, seed=index) + says("hey_jarvis", room, 6.0, len(voice))
        listener = Listener(Ears(), heads(), dict.fromkeys(names, 0.8))
        left = np.round(Heard(voice, both).left * 32767).astype(np.int16)
        heard += any(listener.hear(left[at : at + BLOCK]) for at in range(0, len(left), BLOCK))
    assert heard >= 3


def test_with_headphones_the_person_is_left_as_they_are() -> None:
    voice, person = spoken(8.0), says("hey_jarvis", "office", 4.0, 8 * RATE)
    heard = Heard(voice, person)
    word = slice(int(4.05 * RATE), int(4.6 * RATE))
    # What comes out is a step of 16 ms later than what went in.
    left = heard.left[word.start + 256 : word.stop + 256]
    assert float(np.corrcoef(left, heard.before[word])[0, 1]) > 0.95
    assert heard.other[: int(3.9 * RATE / BLOCK)].max() < 0.5 and heard.other.max() > 0.9


def test_a_line_that_is_opened_anew_has_another_delay_and_is_found_again() -> None:
    echo, voice = Echo(), spoken(6.0)
    Heard(voice, comes_back(voice, "meeting", late=0.12), echo)
    for _ in range(2 * RATE // BLOCK):
        echo.clean(np.zeros(BLOCK, np.int16), np.zeros(0, np.float32))
    again = Heard(voice, comes_back(voice, "meeting", late=0.19), echo)
    assert again.quieter(since=1.5) > 22
    assert again.other.max() < 0.9


@pytest.mark.parametrize("waits", [0.02, 0.05, 0.2])
@pytest.mark.parametrize("room", ROOMS)
def test_its_voice_stays_its_own_when_the_sound_card_has_to_wait(room: str, waits: float) -> None:
    """On a busy computer the next piece came too late now and then. All that was said after it came back later than what
    was known, and for two seconds NEXUS took its own voice for somebody else's, and stopped."""
    voice = spoken(9.0)
    air, given = stumbles(voice, 5.0, waits)
    heard = Heard(voice, comes_back(air, room), given=given)
    assert heard.other.max() < 0.9
    assert heard.quieter(since=5.6) > 20, "and it is taken away as before"


@pytest.mark.parametrize("room", ROOMS)
def test_its_voice_stays_its_own_when_the_microphone_loses_a_piece(room: str) -> None:
    voice, lost = spoken(9.0), 5 * RATE // BLOCK * BLOCK
    back = comes_back(voice, room)
    given = [voice[at : at + BLOCK] for at in range(0, len(voice) // BLOCK * BLOCK, BLOCK)]
    index = lost // BLOCK
    given[index : index + 2] = [np.concatenate(given[index : index + 2])]
    heard = Heard(voice, np.concatenate([back[:lost], back[lost + BLOCK :]]), given=given)
    assert heard.other.max() < 0.9
    assert heard.quieter(since=5.6) > 20


@pytest.mark.parametrize("room", ROOMS)
def test_a_word_soon_after_the_sound_card_had_to_wait_is_noticed(room: str) -> None:
    voice, at = spoken(9.0), 5.6
    air, given = stumbles(voice, 5.0, 0.05)
    heard = Heard(voice, comes_back(air, room) + says("stop", room, at, len(voice)), given=given)
    begin = int(at * RATE / BLOCK)
    assert heard.other[:begin].max() < 0.9
    noticed = np.flatnonzero(heard.other[begin:] > 0.9)
    assert len(noticed), "nobody heard it"
    assert (noticed[0] + 1) * BLOCK / RATE < 0.6


def test_while_nothing_is_played_the_microphone_is_not_touched() -> None:
    echo, block = Echo(), np.arange(BLOCK, dtype=np.int16)
    left = echo.clean(block, np.zeros(0, np.float32))
    assert left.sound is block and left.other == 0
    assert not echo.at_work
    left = echo.clean(block, np.zeros(BLOCK, np.float32))
    assert left.sound is block, "nor while the line is open and silent"
