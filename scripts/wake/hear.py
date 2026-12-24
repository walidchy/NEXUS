"""Turns sound into what the detector sees: one embedding of 96 numbers every 80 ms.

    python hear.py calls <said> <noise> <people> <out.npz>     the wake phrases, in rooms and noise
    python hear.py people <folder with .wav> <out.npy> [hours] ordinary speech or noise, as it is
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from nexus.voice.wake import RATE, SPAN, STEP, WINDOW, Ears


def recording(path: Path) -> np.ndarray:
    import wave

    with wave.open(str(path)) as sound:
        assert (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) == (RATE, 1, 2), path
        return np.frombuffer(sound.readframes(sound.getnframes()), np.int16)


class Room:
    """Puts a clean voice in a room, at a distance, in front of an ordinary microphone, next to noise."""

    def __init__(self, noises: list[np.ndarray], people: list[np.ndarray], seed: int) -> None:
        self.random, self._noises, self._people = np.random.default_rng(seed), noises, people

    def place(self, voice: np.ndarray, clean: bool) -> tuple[np.ndarray, int]:
        """The sound, and the sample at which the voice ends."""
        random, voice = self.random, voice.astype(np.float32) / 32768
        before, after = int(random.uniform(1.6, 2.4) * RATE), int(0.45 * RATE)
        if not clean:
            voice = self._speed(voice)
            if random.random() < 0.7:
                voice = self._echo(voice)
            if random.random() < 0.6:
                voice = self._microphone(voice)
        sound = np.concatenate([np.zeros(before, np.float32), voice, np.zeros(after, np.float32)])
        level = float(np.sqrt((voice**2).mean())) + 1e-6
        if not clean:
            if random.random() < 0.85:
                sound += self._some(self._noises, len(sound), level * 10 ** (-random.uniform(0, 26) / 20))
            if random.random() < 0.3:  # someone was speaking just before
                other = self._some(self._people, before, level * 10 ** (-random.uniform(-2, 14) / 20))
                other[-int(random.uniform(0.05, 0.4) * RATE) :] = 0
                sound[:before] += other
        loudness = 10 ** (random.uniform(-32, -3) / 20) if not clean else 0.4
        sound = sound / max(1e-4, float(np.abs(sound).max())) * loudness
        sound += random.normal(0, 10 ** (random.uniform(-85, -62) / 20), len(sound)).astype(np.float32)
        return np.clip(sound * 32768, -32768, 32767).astype(np.int16), before + len(voice)

    def _some(self, sounds: list[np.ndarray], length: int, level: float) -> np.ndarray:
        sound = sounds[self.random.integers(len(sounds))]
        start = self.random.integers(max(1, len(sound) - length))
        piece = np.resize(sound[start : start + length].astype(np.float32), length)
        return piece / (float(np.sqrt((piece**2).mean())) + 1e-3) * level

    def _speed(self, voice: np.ndarray) -> np.ndarray:
        """Faster and higher, or slower and deeper: it makes another speaker of the same voice."""
        factor = self.random.uniform(0.86, 1.16)
        places = np.arange(0, len(voice) - 1, factor)
        return np.interp(places, np.arange(len(voice)), voice).astype(np.float32)

    def _echo(self, voice: np.ndarray) -> np.ndarray:
        seconds = self.random.uniform(0.08, 0.6)
        tail = self.random.normal(size=int(seconds * RATE)) * np.exp(-6.9 * np.arange(int(seconds * RATE)) / (seconds * RATE))
        tail *= self.random.uniform(0.03, 0.35)
        tail[0] = 1
        size = 1 << int(np.ceil(np.log2(len(voice) + len(tail))))
        full = np.fft.irfft(np.fft.rfft(voice, size) * np.fft.rfft(tail, size), size)[: len(voice)]
        return (full / max(1e-4, np.abs(full).max()) * np.abs(voice).max()).astype(np.float32)

    def _microphone(self, voice: np.ndarray) -> np.ndarray:
        low, high = self.random.uniform(20, 350), self.random.uniform(3200, 7900)
        spectrum, hertz = np.fft.rfft(voice), np.fft.rfftfreq(len(voice), 1 / RATE)
        slope = 10 ** (self.random.uniform(-6, 6) * np.log2(np.maximum(hertz, 60) / 1000) / 3 / 20)
        shape = slope / (1 + (low / np.maximum(hertz, 1)) ** 4) / (1 + (hertz / high) ** 8)
        return np.fft.irfft(spectrum * shape, len(voice)).astype(np.float32)


def calls(said: Path, noise: Path, people: Path, target: Path, copies: int = 4) -> None:
    ears, noises = Ears(), [recording(path) for path in sorted(noise.glob("*.wav"))]
    room = Room(noises, [recording(path) for path in sorted(people.glob("*.wav"))[:400]], seed=11)
    kept: dict[str, list] = {"x": [], "row": [], "clean": []}
    streams: dict[str, list] = {"x": [], "row": []}
    rows: list[dict] = []
    for part in sorted(said.glob("voices-*.json")):
        found, store = json.loads(part.read_text()), np.load(part.with_suffix(".npz"))
        sound, ends = store["sound"], store["ends"]
        for index, row in enumerate(found):
            voice = sound[ends[index - 1] if index else 0 : ends[index]]
            for copy in range(1 + copies if row["phrase"] else 2):
                placed, end = room.place(voice, clean=copy == 0)
                seen = ears.embeddings(placed)
                if not row["phrase"]:
                    streams["x"].append(seen.astype(np.float16))
                    streams["row"].append(np.full(len(seen), len(rows)))
                    continue
                # The windows that end between the last sound of the phrase and a quarter of a second later.
                finish = np.arange(len(seen)) * STEP + SPAN
                for last in np.flatnonzero((finish >= end - 400) & (finish <= end + 0.26 * RATE)):
                    if last >= WINDOW - 1:
                        kept["x"].append(seen[last - WINDOW + 1 : last + 1].astype(np.float16))
                        kept["row"].append(len(rows))
                        kept["clean"].append(copy == 0)
            rows.append(row)
        print(part.name, len(kept["x"]), "windows,", sum(map(len, streams["x"])), "steps of other sentences", flush=True)
    np.savez(
        target,
        calls=np.stack(kept["x"]),
        call_row=np.array(kept["row"]),
        call_clean=np.array(kept["clean"]),
        others=np.concatenate(streams["x"]),
        other_row=np.concatenate(streams["row"]),
    )
    target.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False))


def people(folder: Path, target: Path, hours: float) -> None:
    ears, seen, total = Ears(), [], 0
    paths = sorted(folder.rglob("*.wav"))
    np.random.default_rng(3).shuffle(paths)
    for path in paths:
        sound = recording(path)
        seen.append(ears.embeddings(sound).astype(np.float16))
        total += len(sound)
        if total / RATE / 3600 >= hours:
            break
    np.save(target, np.concatenate(seen))
    print(target.name, round(total / RATE / 3600, 2), "hours", sum(map(len, seen)), "steps")


if __name__ == "__main__":
    if sys.argv[1] == "calls":
        calls(*(Path(name) for name in sys.argv[2:6]))
    else:
        people(Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4]) if len(sys.argv) > 4 else 99)
