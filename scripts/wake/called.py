"""How surely NEXUS hears its name, and how often it only thinks so: the detector with the hearing behind it, as NEXUS uses them.

    python called.py calls DATA <models> [folder of the detectors]      by voices that nothing was taught with
    python called.py quiet DATA <models> [folder of the detectors]      the same, softer and softer, as from far away
    python called.py breath DATA <models> [folder of the detectors]     calls with an order right after them, in one breath
    python called.py hours DATA <models> [folder of the detectors]      people, television and music, and nobody who calls
    python called.py more DATA <models> [folder of the detectors]       the same with another day of recordings
    python called.py last DATA <models> [folder of the detectors]       and with a third one, when everything has been chosen
    python called.py near DATA <models> [folder of the detectors]       sentences made to be mistaken for a call
    python called.py owner DATA <models> [folder of the detectors]      calls and hours, by a NEXUS that has learned a voice
    python called.py darija DATA <models> [folder of the detectors]     calls and hours, with the hearing for Darija

`<models>` is the models folder of an installed NEXUS, for the hearing. DATA is what `gather.py` and `speak.py` made. The
detectors are those of NEXUS, or `wake.npz` and `fi9.npz` in a folder of their own.

A sound the detector is sure of wakes NEXUS at once. One that may have been a call is read by the hearing, and wakes it when
its name ends it or begins an order (`nexus.voice.engine.is_call`). So is one that came out of the middle of a sentence. Of
what is hardly like a call at most six are read in ten minutes, so a television that goes on for hours is followed with
that rule too.
"""

import os
import re
import sys
from collections import Counter, deque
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
from nexus.voice.engine import _PAUSE, detector, is_call, voiced
from nexus.voice.hearing import Fihria, Parakeet, VoiceError
from nexus.voice.owner import Numbers, Owner
from nexus.voice.wake import MODELS, Ears, Head, Heard, Listener

PHRASES = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
ASKED_FOR = ("hey_nexus",)  # it is not listened for until somebody turns it on, so it is measured by itself
MOST = 160  # calls of each phrase in each language
TAUGHT_TOO = ("kokoro-int8-multi-lang-v1_0", 30)  # kept apart in French and Arabic, but it taught in English
ORDINARY = 2000.0  # how loud the loudest block of a voice is that is heard well


@dataclass(frozen=True)
class Wakes:
    second: float
    phrase: str
    at_once: bool
    score: float
    said: str = ""


class Hearing:
    """The detector, and the hearing for what it is not sure of."""

    def __init__(
        self, models: Path, detectors: Path = MODELS, phrases: tuple[str, ...] = PHRASES, hears: str = "european"
    ) -> None:
        known = [Head.load(detectors / name) for name in ("wake.npz", "fi9.npz")]
        sure = assistant.levels(known, phrases, hears)
        self._listeners = {
            knows: Listener(
                Ears(), known, sure, dict.fromkeys(sure, assistant._PERHAPS_MINE if knows else assistant._PERHAPS)
            )
            for knows in (False, True)
        }
        downloads = Downloads(models, Bus())
        self._reads = Fihria(downloads) if hears == "darija" else Parakeet(downloads)
        self.voices = Owner(downloads)
        self._notices = detector(_PAUSE)
        self.read, self.one_level = 0, False

    def follow(self, sound: Pcm, rested: bool = True, owner: Numbers | None = None) -> Iterator[Wakes]:
        """Every time NEXUS would wake. `rested` begins in a quiet room, with nothing read lately. `owner` is the print of
        the voice it has learned."""
        self._listener = self._listeners[owner is not None]
        if rested:
            self._listener.forget()
            self._past: deque[Pcm] = deque(maxlen=assistant._PAST)
            self._read_at: deque[float] = deque(maxlen=assistant._LOOKS)
            self._later: tuple[Heard, float] | None = None
            self._at = 0
        for begin in range(0, len(sound) - BLOCK + 1, BLOCK):
            block = sound[begin : begin + BLOCK]
            self._past.append(block)
            if self.one_level:
                block = at_one_level(self._past)
            self._at += BLOCK
            now = self._at / RATE
            if heard := self._listener.hear(block):
                like = None if owner is None else self._like(owner)
                heard = assistant.weighed(heard, like, assistant.stands_alone(list(self._past), self._speech))
            if heard and heard.sure:
                yield Wakes(now, heard.phrase, True, heard.score)
                continue
            if heard and heard.early:
                self._later = heard, now + assistant._ITS_END
                continue
            if self._later and now >= self._later[1]:
                heard, self._later = self._later[0], None
            if heard and assistant.worth_reading(heard, now, self._read_at):
                self._read_at.append(now)
                self.read += 1
                sound = np.concatenate(self._past).astype(np.float32) / 32768
                try:
                    text = self._reads.read(sound, assistant.expected(heard))
                except VoiceError:  # it is started anew
                    text = self._reads.read(sound, assistant.expected(heard))
                if is_call(text, heard.score):
                    yield Wakes(now, heard.phrase, False, heard.score, text)

    def _speech(self, sound: np.ndarray, seconds: float) -> float:
        return voiced(self._notices, sound, seconds)

    def _like(self, owner: Numbers) -> float:
        call = list(self._past)[-round(assistant.THE_CALL * RATE / BLOCK) :]
        return float(self.voices.numbers(np.concatenate(call).astype(np.float32) / 32768) @ owner)


def at_one_level(past: Iterable[Pcm]) -> Pcm:
    """The last block, as much louder as the loudest of the last ones is softer than an ordinary voice. Never softer."""
    *_, last = past
    loudest = max(float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) for block in past)
    return np.clip(np.round(last * float(np.clip(ORDINARY / max(loudest, 1.0), 1.0, 30.0))), -32768, 32767).astype(
        np.int16
    )


Reader = tuple[str, int, str]  # who read the three sentences of a lesson: the voice, which one of it, the language


def workers(hears: str) -> int:
    """The hearing for Darija is a program of its own, and each of these processes starts one."""
    return 2 if hears == "darija" else os.cpu_count() or 1


_hearing: Hearing | None = None
_said: Said | None = None
_read: Said | None = None
_room: list[np.ndarray] = []


def _begin(
    data: Path, models: Path, detectors: Path, phrases: tuple[str, ...] = PHRASES, hears: str = "european"
) -> None:
    global _hearing, _said, _read
    _hearing = Hearing(models, detectors, phrases, hears)
    _said = Said(*sorted((data / "said").glob("voices-*.npz")), *sorted((data / "said-fi9").glob("voices-*.npz")))
    _read = Said(*sorted((data / "said-read").glob("voices-*.npz")))
    _room[:] = []


def _placed(data: Path, said: Said, index: int, quiet: bool, softer: float = 0.0) -> Pcm:
    """What somebody says, in a room of its own. The room goes on after it, so that the second look has its moment."""
    if not _room:
        _room.extend(_noises(data))
    placed, _ = Room(_room[0], _room[1], seed=index).place(said.raw(index), clean=quiet)
    if softer:
        loud = placed.astype(np.float32) * 10 ** (softer / 20) + np.random.default_rng(index).normal(0, 6, len(placed))
        placed = np.clip(np.round(loud), -32768, 32767).astype(np.int16)
    still = np.random.default_rng(index).normal(0, max(1.0, float(np.std(placed[: RATE // 2]))), int(1.2 * RATE))
    return np.concatenate([placed, np.clip(still, -32768, 32767).astype(np.int16)])


def _called(job: tuple[Path, int, bool, float, bool, Reader | None]) -> tuple[bool, bool, str]:
    """Whether a call was heard at once, whether it was heard at all, and what the hearing wrote."""
    data, index, quiet, softer, one_level, reader = job
    assert _hearing and _said
    _hearing.one_level = one_level
    owner = None if reader is None else _lesson(reader, index, quiet)
    found = list(_hearing.follow(_placed(data, _said, index, quiet, softer), owner=owner))
    return any(one.at_once for one in found), bool(found), " | ".join(one.said for one in found)


def _in_one_breath(job: tuple[Path, int, bool]) -> tuple[bool, bool]:
    """The same for a call with an order right after it."""
    data, index, quiet = job
    assert _hearing and _read
    found = list(_hearing.follow(_placed(data, _read, index, quiet)))
    return any(one.at_once for one in found), bool(found)


def _noises(data: Path) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Sounds of a home and people, from recordings that nothing was taught with."""
    noise, people = sorted((data / "noise-test").glob("*.wav")), sorted((data / "people-test").glob("*.wav"))[:400]
    return [recording(path) for path in noise], [recording(path) for path in people]


def who(row: dict[str, object]) -> str:
    return "en, accent" if "l2arctic" in str(row["voice"]) else str(row["language"])


def chosen(data: Path, phrases: tuple[str, ...] = PHRASES) -> dict[tuple[str, str], list[int]]:
    """The calls that are kept apart: up to so many of each phrase in each language, by as many voices as there are."""
    said = Said(*sorted((data / "said").glob("voices-*.npz")), *sorted((data / "said-fi9").glob("voices-*.npz")))
    by: dict[tuple[str, str], list[int]] = {}
    for index in np.random.default_rng(29).permutation(len(said.rows)):
        row = said.rows[index]
        if row["test"] and row["phrase"] in phrases and (row["voice"], row["id"]) != TAUGHT_TOO:
            by.setdefault((str(row["phrase"]), who(row)), []).append(int(index))
    return {kind: rows[:MOST] for kind, rows in by.items()}


def calls(
    data: Path,
    models: Path,
    detectors: Path,
    softer: Iterable[float] = (0.0,),
    phrases: tuple[str, ...] = PHRASES,
    hears: str = "european",
) -> None:
    by = chosen(data, phrases)
    with Pool(workers(hears), _begin, (data, models, detectors, phrases, hears)) as pool:
        for less, one_level in [(less, one) for less in softer for one in ((False, True) if less else (False,))]:
            how = f", {less:.0f} dB softer{', brought to one level' if one_level else ''}" if less else ""
            print(f"heard at once and in all, of a hundred calls{how}")
            for phrase in phrases:
                line = []
                for (name, language), rows in sorted(by.items()):
                    if name != phrase or language not in {"en", "en, accent", "fr", "ar"}:
                        continue
                    shares = []
                    for quiet in (True, False):
                        found = pool.map(_called, [(data, index, quiet, less, one_level, None) for index in rows], 4)
                        shares.append(
                            "/".join(f"{np.mean([one[place] for one in found]) * 100:.0f}" for place in (0, 1))
                        )
                    line.append(f"{language} ({len(rows)}) quiet {shares[0]} noisy {shares[1]}")
                print(f"  {phrase:15} " + "   ".join(line), flush=True)


def breath(data: Path, models: Path, detectors: Path, hears: str = "european") -> None:
    """The sentences of a lesson begin with a call, and nobody waits before the order."""
    by: dict[str, list[int]] = {}
    for index, row in enumerate(Said(*sorted((data / "said-read").glob("voices-*.npz"))).rows):
        if (row["voice"], row["id"]) != TAUGHT_TOO:
            by.setdefault(who(row), []).append(index)
    print("an order in one breath with the call, heard at once and in all, of a hundred")
    with Pool(workers(hears), _begin, (data, models, detectors, PHRASES, hears)) as pool:
        for language, rows in sorted(by.items()):
            shares = []
            for quiet in (True, False):
                found = pool.map(_in_one_breath, [(data, index, quiet) for index in rows], 4)
                shares.append("/".join(f"{np.mean([one[place] for one in found]) * 100:.0f}" for place in (0, 1)))
            print(f"  {language:11} ({len(rows)}) quiet {shares[0]} noisy {shares[1]}", flush=True)


def _followed(job: tuple[str, list[Path], int, Reader | None]) -> tuple[str, float, int, list[str]]:
    name, paths, most, reader = job
    assert _hearing
    owner = None if reader is None else _lesson(reader, 0, True)
    before, found, length = _hearing.read, [], 0
    for path in paths:
        sound = recording(path)
        found += [
            f"{path.name} at {one.second:.0f} s: {one.phrase} {one.score} {'at once' if one.at_once else one.said}"
            for one in _hearing.follow(np.concatenate([sound, np.zeros(RATE // 2, np.int16)]), length == 0, owner)
        ]
        length += len(sound) + RATE // 2
        if length > most * RATE:
            break
    return name, length / RATE / 3600, _hearing.read - before, found


SETS = {
    "people reading aloud, English": "people-test",
    "people reading aloud, French": "talk-test/fr_fr",
    "people reading aloud, Arabic": "talk-test/ar_eg",
    "Moroccans talking": "darija-test",
    "sounds of a home and a street": "noise-test",
    "music, ten kinds": "music-test",
    "a television": "television-test",
}
ANOTHER_DAY = {
    "people reading aloud, English": "english",
    "people reading aloud, French": "french",
    "Moroccans talking": "darija",
    "music, eight kinds": "music",
    "a television": "television",
}


def hours(
    data: Path,
    models: Path,
    detectors: Path,
    owner: Reader | None = None,
    sets: dict[str, str] = SETS,
    phrases: tuple[str, ...] = PHRASES,
    hears: str = "european",
) -> None:
    jobs = []
    for name, folder in sets.items():
        paths = sorted((data / folder).rglob("*.wav"))
        np.random.default_rng(5).shuffle(paths)  # type: ignore[arg-type]
        jobs += [(name, paths[part::4], 3600 * 9, owner) for part in range(4) if paths]
    total = 0.0
    with Pool(workers(hears), _begin, (data, models, detectors, phrases, hears)) as pool:
        rows = pool.map(_followed, jobs, 1)
    for name in sets:
        mine = [row for row in rows if row[0] == name]
        if mine:
            long, wrong = sum(row[1] for row in mine), [line for row in mine for line in row[3]]
            total += long
            print(f"  {name:32} {long:5.2f} h   woke {len(wrong)}   read {sum(row[2] for row in mine)}", flush=True)
            for line in wrong:
                print("      ", line)
    print(
        f"  {'all of it':32} {total:5.2f} h   woke {sum(len(row[3]) for row in rows)}   read {sum(row[2] for row in rows)}"
    )


def _nearly(job: tuple[Path, int]) -> list[Wakes]:
    data, index = job
    global _said
    assert _hearing
    if len(_room) != 1:
        _said, _room[:] = Said(*sorted((data / "said-near").glob("voices-*.npz"))), [np.zeros(0)]
    assert _said
    sound = np.concatenate([np.zeros(RATE, np.int16), _said.raw(index), np.zeros(RATE * 6 // 5, np.int16)])
    hum = np.random.default_rng(index).normal(0, 8, len(sound))
    return list(_hearing.follow(np.clip(np.round(sound + hum), -32768, 32767).astype(np.int16)))


def near(data: Path, models: Path, detectors: Path) -> None:
    said = Said(*sorted((data / "said-near").glob("voices-*.npz")))
    # “Hey Jarvis” and its like are among what the detector of another phrase must not answer to. Here they are calls.
    call = re.compile(r"(?i)^(hey|hé|wake up)\W+jarvis|^هاي جارفيس")
    rows = [index for index, row in enumerate(said.rows) if not call.search(str(row["text"]))]
    with Pool(os.cpu_count(), _begin, (data, models, detectors)) as pool:
        found = pool.map(_nearly, [(data, index) for index in rows], 8)
    named = [bool(re.search(r"(?i)jarvis|جارفيس", str(said.rows[index]["text"]))) for index in rows]
    for what, wanted in (("with its name in them", True), ("without its name", False)):
        some = [(index, wakes) for index, wakes, has in zip(rows, found, named, strict=True) if has is wanted]
        long = sum(len(said.raw(index)) for index, _ in some) / RATE / 60
        at_once, read = (sum(any(one.at_once is sure for one in wakes) for _, wakes in some) for sure in (True, False))
        print(f"{len(some)} sentences {what}, {long:.0f} min: woke at once {at_once}, after it was read {read}")
        texts = Counter(
            f"{said.rows[index]['text']} ({'at once' if one.at_once else one.said})"
            for index, wakes in some
            for one in wakes
        )
        print("   ", ", ".join(f"{text} {count}" for text, count in texts.most_common(25)))


# -- a voice that it has learned --------------------------------------------------------------


def _readers(read: Said) -> dict[Reader, list[int]]:
    """Whoever read all three sentences of a lesson."""
    by: dict[Reader, list[int]] = {}
    for index, row in enumerate(read.rows):
        by.setdefault((str(row["voice"]), int(str(row["id"])), str(row["language"])), []).append(index)
    return {reader: rows for reader, rows in by.items() if len(rows) == 3}


def _lesson(reader: Reader, seed: int, quiet: bool) -> Numbers:
    """The print of a reader, made as NEXUS makes it, and at home: the room and the microphone are those that the call
    with this seed is placed in. A noisy room also makes another speaker of a voice, and this is that speaker."""
    assert _hearing and _read
    nothing, prints = [np.zeros(4 * RATE, np.int16)], []
    for index in _readers(_read)[reader]:
        voice = _read.raw(index)
        sound, end = Room(nothing, nothing, seed=seed).place(voice, clean=quiet)
        prints.append(_hearing.voices.numbers(sound[int(1.75 * RATE) : end + RATE // 5].astype(np.float32) / 32768))
    mean = np.mean(prints, axis=0)
    return np.asarray(mean / np.linalg.norm(mean), np.float32)


def owner(data: Path, models: Path, detectors: Path) -> None:
    """Its owner calls, a guest calls, and nobody does."""
    readers = _readers(Said(*sorted((data / "said-read").glob("voices-*.npz"))))
    said = Said(*sorted((data / "said").glob("voices-*.npz")), *sorted((data / "said-fi9").glob("voices-*.npz")))
    everybody, chance = list(readers), np.random.default_rng(31)
    with Pool(os.cpu_count(), _begin, (data, models, detectors)) as pool:
        for who_calls in ("nobody is known", "the owner", "a guest"):
            print(f"heard at once and in all, of a hundred calls: {who_calls}")
            for phrase in PHRASES:
                line = []
                for (name, language), rows in sorted(chosen(data).items()):
                    if name != phrase or language not in {"en", "en, accent", "fr", "ar"}:
                        continue
                    jobs = []
                    for index in rows:
                        row = said.rows[index]
                        mine = (str(row["voice"]), int(str(row["id"])), str(row["language"]))
                        others = [one for one in everybody if one[:2] != mine[:2]]
                        known = {
                            "nobody is known": None,
                            "the owner": mine,
                            "a guest": others[int(chance.integers(len(others)))],
                        }
                        if mine in readers:
                            jobs.append((data, index, 0.0, known[who_calls]))
                    shares = []
                    for quiet in (True, False):
                        found = pool.map(
                            _called,
                            [(data, index, quiet, less, False, reader) for data, index, less, reader in jobs],
                            4,
                        )
                        shares.append(
                            "/".join(f"{np.mean([one[place] for one in found]) * 100:.0f}" for place in (0, 1))
                        )
                    line.append(f"{language} ({len(jobs)}) quiet {shares[0]} noisy {shares[1]}")
                print(f"  {phrase:15} " + "   ".join(line), flush=True)
    for one in (everybody[int(at)] for at in chance.integers(len(everybody), size=2)):
        print("nobody calls, and it has learned the voice", *one)
        hours(data, models, detectors, one)


if __name__ == "__main__":
    what, first, second = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    own = Path(sys.argv[4]) if len(sys.argv) > 4 else MODELS
    if what == "calls":
        calls(first, second, own)
        calls(first, second, own, phrases=ASKED_FOR)
    elif what == "quiet":
        calls(first, second, own, (-10.0, -20.0, -30.0))
    elif what == "breath":
        breath(first, second, own)
    elif what == "owner":
        owner(first, second, own)
    elif what == "darija":
        calls(first, second, own, hears="darija")
        breath(first, second, own, hears="darija")
        hours(first, second, own, hears="darija")
    elif what == "near":
        near(first, second, own)
    elif what in {"more", "last"}:
        hours(first, second, own, sets={name: f"{what}-test/{folder}" for name, folder in ANOTHER_DAY.items()})
    else:
        hours(first, second, own)
        print("the same for", *ASKED_FOR)
        hours(first, second, own, phrases=ASKED_FOR)
