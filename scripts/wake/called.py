"""How surely NEXUS hears its name, and how often it only thinks so: the detector with the hearing behind it, as NEXUS uses them.

    python called.py calls DATA <models> [folder of the detectors]      by voices that nothing was taught with
    python called.py quiet DATA <models> [folder of the detectors]      the same, softer and softer, as from far away
    python called.py hours DATA <models> [folder of the detectors]      people, television and music, and nobody who calls

`<models>` is the models folder of an installed NEXUS, for the hearing. DATA is what `gather.py` and `speak.py` made. The
detectors are those of NEXUS, or `wake.npz` and `fi9.npz` in a folder of their own.

A sound the detector is sure of wakes NEXUS at once. One that may have been a call is read by the hearing, and wakes it
when its name is in it (`nexus.voice.assistant`). At most six are read in ten minutes, so a television that goes on for hours
is followed with that rule too.
"""

import sys
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from apart import Said
from hear import Room, recording

from nexus.application.bus import Bus
from nexus.infrastructure.downloads import Downloads
from nexus.infrastructure.sound import BLOCK, RATE, Pcm
from nexus.voice import assistant
from nexus.voice.engine import is_call
from nexus.voice.hearing import Parakeet
from nexus.voice.wake import MODELS, Ears, Head, Listener

PHRASES = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
MOST = 160  # calls of each phrase in each language


@dataclass(frozen=True)
class Wakes:
    second: float
    phrase: str
    at_once: bool
    score: float
    said: str = ""


class Hearing:
    """The detector, and the hearing for what it is not sure of."""

    def __init__(self, models: Path, detectors: Path = MODELS) -> None:
        known = [Head.load(detectors / name) for name in ("wake.npz", "fi9.npz")]
        sure = assistant.thresholds(known, PHRASES, 0.5)
        self._listener = Listener(Ears(), known, sure, dict.fromkeys(sure, assistant._PERHAPS))
        self._reads = Parakeet(Downloads(models, Bus()))
        self.read = 0

    def follow(self, sound: Pcm, rested: bool = True) -> Iterator[Wakes]:
        """Every time NEXUS would wake. `rested` begins in a quiet room, with nothing read lately."""
        if rested:
            self._listener.forget()
            self._past: deque[Pcm] = deque(maxlen=assistant._PAST)
            self._read_at: deque[int] = deque(maxlen=assistant._LOOKS)
            self._at = 0
        for begin in range(0, len(sound) - BLOCK + 1, BLOCK):
            block = sound[begin : begin + BLOCK]
            self._past.append(block)
            self._at += BLOCK
            heard = self._listener.hear(block)
            if heard is None:
                continue
            if heard.sure:
                yield Wakes(self._at / RATE, heard.phrase, True, heard.score)
                continue
            often = len(self._read_at) == assistant._LOOKS and self._at - self._read_at[0] < assistant._LOOKS_IN * RATE
            if not often:
                self._read_at.append(self._at)
                self.read += 1
                text = self._reads.read(np.concatenate(self._past).astype(np.float32) / 32768, "")
                if is_call(text):
                    yield Wakes(self._at / RATE, heard.phrase, False, heard.score, text)


_hearing: Hearing | None = None
_said: Said | None = None
_room: list[np.ndarray] = []


def _begin(data: Path, models: Path, detectors: Path) -> None:
    global _hearing, _said
    _hearing = Hearing(models, detectors)
    _said = Said(*sorted((data / "said").glob("voices-*.npz")), *sorted((data / "said-fi9").glob("voices-*.npz")))
    _room[:] = []


def _called(job: tuple[Path, int, bool, float]) -> tuple[bool, bool, str]:
    """Whether a call was heard at once, whether it was heard at all, and what the hearing wrote."""
    data, index, quiet, softer = job
    assert _hearing and _said
    if not _room:
        _room.extend(_noises(data))
    room = Room(_room[0], _room[1], seed=index)
    voice = _said.raw(index)
    placed, _ = room.place(voice, clean=quiet)
    if softer:
        loud = placed.astype(np.float32) * 10 ** (softer / 20) + np.random.default_rng(index).normal(0, 6, len(placed))
        placed = np.clip(np.round(loud), -32768, 32767).astype(np.int16)
    # The room goes on after the call, so that the second look has its moment.
    still = np.random.default_rng(index).normal(0, max(1.0, float(np.std(placed[: RATE // 2]))), int(1.2 * RATE))
    found = list(_hearing.follow(np.concatenate([placed, np.clip(still, -32768, 32767).astype(np.int16)])))
    return any(one.at_once for one in found), bool(found), " | ".join(one.said for one in found)


def _noises(data: Path) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Sounds of a home and people, from recordings that nothing was taught with."""
    noise, people = sorted((data / "noise-test").glob("*.wav")), sorted((data / "people-test").glob("*.wav"))[:400]
    return [recording(path) for path in noise], [recording(path) for path in people]


def who(row: dict[str, object]) -> str:
    return "en, accent" if "l2arctic" in str(row["voice"]) else str(row["language"])


def chosen(data: Path) -> dict[tuple[str, str], list[int]]:
    """The calls that are kept apart: up to so many of each phrase in each language, by as many voices as there are."""
    said = Said(*sorted((data / "said").glob("voices-*.npz")), *sorted((data / "said-fi9").glob("voices-*.npz")))
    by: dict[tuple[str, str], list[int]] = {}
    for index in np.random.default_rng(29).permutation(len(said.rows)):
        row = said.rows[index]
        if row["test"] and row["phrase"] in PHRASES and (kept := by.setdefault((str(row["phrase"]), who(row)), [])) is not None:
            if len(kept) < MOST:
                kept.append(int(index))
    return by


def calls(data: Path, models: Path, detectors: Path, softer: Iterable[float] = (0.0,)) -> None:
    by = chosen(data)
    with Pool(2, _begin, (data, models, detectors)) as pool:
        for less in softer:
            print(f"heard at once and in all, of a hundred calls{f', {less:.0f} dB softer' if less else ''}")
            for phrase in PHRASES:
                line = []
                for (name, language), rows in sorted(by.items()):
                    if name != phrase or language not in {"en", "en, accent", "fr", "ar"}:
                        continue
                    shares = []
                    for quiet in (True, False):
                        found = pool.map(_called, [(data, index, quiet, less) for index in rows], 4)
                        shares.append("/".join(f"{np.mean([one[place] for one in found]) * 100:.0f}" for place in (0, 1)))
                    line.append(f"{language} ({len(rows)}) quiet {shares[0]} noisy {shares[1]}")
                print(f"  {phrase:15} " + "   ".join(line), flush=True)


def _followed(job: tuple[str, list[Path], int]) -> tuple[str, float, int, list[str]]:
    name, paths, most = job
    assert _hearing
    before, found, length = _hearing.read, [], 0
    for path in paths:
        sound = recording(path)
        found += [
            f"{path.name} at {one.second:.0f} s: {one.phrase} {one.score} {'at once' if one.at_once else one.said}"
            for one in _hearing.follow(np.concatenate([sound, np.zeros(RATE // 2, np.int16)]), rested=length == 0)
        ]
        length += len(sound) + RATE // 2
        if length > most * RATE:
            break
    return name, length / RATE / 3600, _hearing.read - before, found


def hours(data: Path, models: Path, detectors: Path) -> None:
    sets = {
        "people reading aloud, English": "people-test",
        "people reading aloud, French": "talk-test/fr_fr",
        "people reading aloud, Arabic": "talk-test/ar_eg",
        "Moroccans talking": "darija-test",
        "sounds of a home and a street": "noise-test",
        "music, ten kinds": "music-test",
        "a television": "television-test",
    }
    jobs = []
    for name, folder in sets.items():
        paths = sorted((data / folder).rglob("*.wav"))
        np.random.default_rng(5).shuffle(paths)  # type: ignore[arg-type]
        jobs += [(name, paths[part::4], 3600 * 9) for part in range(4) if paths]
    total = 0.0
    with Pool(2, _begin, (data, models, detectors)) as pool:
        rows = pool.map(_followed, jobs, 1)
    for name in sets:
        mine = [row for row in rows if row[0] == name]
        if mine:
            long, wrong = sum(row[1] for row in mine), [line for row in mine for line in row[3]]
            total += long
            print(f"  {name:32} {long:5.2f} h   woke {len(wrong)}   read {sum(row[2] for row in mine)}", flush=True)
            for line in wrong:
                print("      ", line)
    print(f"  {'all of it':32} {total:5.2f} h   woke {sum(len(row[3]) for row in rows)}")


if __name__ == "__main__":
    what, first, second = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    own = Path(sys.argv[4]) if len(sys.argv) > 4 else MODELS
    if what == "calls":
        calls(first, second, own)
    elif what == "quiet":
        calls(first, second, own, (-10.0, -20.0, -30.0))
    else:
        hours(first, second, own)
