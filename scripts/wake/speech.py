"""How well it is noticed that somebody speaks, and how often it is nobody.

    python speech.py measure DATA

DATA holds `words/<word>/*.wav`, single words said by many people (the test set of Speech Commands, by Google,
CC BY 4.0), and `noise-test` and `music-test`, which gather.py fills. Nothing is taught here: the detector is Silero
VAD as it comes, and only how sure it has to be, and for how long, is decided by these numbers.

A word alone is the hardest thing to notice, and the one that matters most. “Stop” is all that somebody says who wants
NEXUS to stop.
"""

import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from nexus.voice.engine import detector
from nexus.voice.hearing import RATE

random = np.random.default_rng(3)
WORDS = ("yes", "no", "stop", "go", "up", "off", "on")
# How loud the word is at its loudest, and how loud the room is all the time.
NEAR, FAR, LOUD_ROOM = (0.25, 0.0004), (0.04, 0.001), (0.03, 0.002)


def recording(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float32) / 32768


def noticed(sound: np.ndarray) -> int:
    """How many times somebody began to speak, as the detector sees it."""
    ear, times, speaking = detector(0.5), 0, False
    for at in range(0, len(sound) - 511, 512):
        ear.accept_waveform(sound[at : at + 512])
        now = ear.is_speech_detected()
        times += now and not speaking
        speaking = now
    return times


def room(seconds: float, loud: float) -> np.ndarray:
    return random.normal(0, loud, int(seconds * RATE)).astype(np.float32)


def measure(data: Path) -> None:
    words = [recording(path) for word in WORDS for path in sorted((data / "words" / word).glob("*.wav"))[::7]]
    words = [word / np.abs(word).max() for word in words if np.abs(word).max() > 0.02]
    for name, (loud, around) in {"near": NEAR, "far": FAR, "far, in a loud room": LOUD_ROOM}.items():
        missed = 0
        for word in words:
            sound = room(1.2 + len(word) / RATE + 0.01, around)
            sound[int(0.6 * RATE) :][: len(word)] += word * loud
            missed += noticed(sound) == 0
        print(f"{len(words)} words, {name}: {missed / len(words):.0%} not noticed")
    for kind in ("noise-test", "music-test"):
        sounds = [recording(path) for path in sorted((data / kind).glob("*.wav"))]
        sounds = [sound * (0.1 / (np.abs(sound).max() + 1e-6)) for sound in sounds]
        minutes = sum(map(len, sounds)) / RATE / 60
        print(f"{minutes:.0f} minutes of {kind}: taken for a voice {sum(map(noticed, sounds))} times")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["measure", data]:
            measure(Path(data))
        case _:
            sys.exit(__doc__)
