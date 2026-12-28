"""What the finished detector does with sound it was never trained on: music, a television, and NEXUS itself.

    python rooms.py <wake.npz> music <genres.tar.gz of GTZAN> <folder with .wav of speech>
    python rooms.py <wake.npz> own <the models folder of an installed NEXUS> [speaker ...]

`music` plays an hour of ten kinds of music, and half an hour of a television: people talking over music.
`own` lets NEXUS say every sentence it knows, in English and in French, and listens to it. A sentence in which
NEXUS says its own name is counted apart: while it runs, NEXUS knows where in its own words that happens.

Each line is the number of times NEXUS would have woken, for the three ways its ear can be set.
"""

import asyncio
import io
import sys
import tarfile
import tempfile
from pathlib import Path

import numpy as np
import soundfile
from scipy.signal import resample_poly

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from hear import recording
from train import alarms, all_scores

from nexus.voice.wake import RATE, STEP, Ears, Head

EARS = {"careful": 0.93, "balanced": 0.8, "keen": 0.5}


def at_16k(sound: np.ndarray, rate: int) -> np.ndarray:
    if sound.ndim > 1:
        sound = sound.mean(axis=1)
    if rate != RATE:
        shared = int(np.gcd(rate, RATE))
        sound = resample_poly(sound, RATE // shared, rate // shared)
    return np.asarray(sound, np.float32)


def as_heard(sound: np.ndarray, peak: float = 0.3) -> np.ndarray:
    """As loud as a voice at arm's length, in the numbers a microphone gives."""
    return np.asarray(np.clip(sound / max(1e-4, float(np.abs(sound).max())) * peak, -1, 1) * 32767, np.int16)


def told(name: str, head: Head, ears: Ears, sound: np.ndarray) -> None:
    scores = all_scores(head, ears.embeddings(sound).astype(np.float32))
    minutes = len(sound) / RATE / 60
    for column, phrase in enumerate(head.names):
        counts = "  ".join(f"{ear} {alarms(scores[:, column], level):3d}" for ear, level in EARS.items())
        print(f"{name:34} {minutes:6.1f} min  {phrase:15} {counts}", flush=True)


def music(head: Head, packed: Path, speech: Path) -> None:
    ears, songs = Ears(), []
    with tarfile.open(packed) as archive:
        for member in archive:
            name = Path(member.name).name
            # Every eighth recording of each of the ten kinds: 13 times half a minute of each. A Mac left
            # files beside them that only look like recordings.
            wanted = name.endswith(".wav") and not name.startswith(".") and int(name.split(".")[-2]) % 8 == 0
            if wanted and (file := archive.extractfile(member)):
                sound, rate = soundfile.read(io.BytesIO(file.read()), dtype="float32")
                songs.append(at_16k(sound, rate))
    played = np.concatenate(songs)
    told("music, ten kinds", head, ears, as_heard(played))
    paths = sorted(speech.rglob("*.wav"))
    np.random.default_rng(9).shuffle(paths)
    said: list[np.ndarray] = []
    while sum(map(len, said)) < RATE * 60 * 30:
        said.append(recording(paths[len(said)]).astype(np.float32) / 32768)
    talk = np.concatenate(said)[: len(played)]
    under = played[: len(talk)]
    # People talking over music, as loud as it and twice as loud as it.
    level = float(np.sqrt((talk**2).mean()) / np.sqrt((under**2).mean()))
    told("television, speech as loud as music", head, ears, as_heard(talk + under * level))
    told("television, speech twice as loud", head, ears, as_heard(talk + under * level * 0.5))


async def own(head: Head, models: Path, speakers: list[str]) -> None:
    from nexus.application.say import PHRASES
    from nexus.bootstrap import build

    class Filled(dict[str, str]):
        def __missing__(self, key: str) -> str:
            return (
                "3" if key in {"count", "value", "at", "total", "plans", "programs", "port", "minutes"} else "Sentinel"
            )

    nexus = build(Path(tempfile.mkdtemp()))
    nexus.downloads.folder = models
    ears = Ears()
    for speaker in speakers:
        nexus.settings.update({"voice": {"speaker": speaker}})
        plain: list[np.ndarray] = []
        named: list[np.ndarray] = []
        for english, french, _ in PHRASES.values():
            for text, language in ((english, "en"), (french, "fr")):
                sentence = text.format_map(Filled())
                sound, rate = await nexus.voice.sound(sentence, language)
                heard = np.concatenate([at_16k(np.asarray(sound, np.float32), rate), np.zeros(RATE // 3, np.float32)])
                (named if "nexus" in sentence.casefold() or "jarvis" in sentence.casefold() else plain).append(heard)
        # As the loudspeaker of a laptop reaches its own microphone.
        told(f"NEXUS itself, {speaker}", head, ears, as_heard(np.concatenate(plain), 0.2))
        told(f"NEXUS saying its name, {speaker}", head, ears, as_heard(np.concatenate(named), 0.2))
    nexus.database.close()


if __name__ == "__main__":
    known = Head.load(Path(sys.argv[1]))
    print(f"one look every {STEP / RATE * 1000:.0f} ms; the columns are how often NEXUS would wake")
    if sys.argv[2] == "music":
        music(known, Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        asyncio.run(own(known, Path(sys.argv[3]), sys.argv[4:] or ["atlas", "vega", "castor"]))
