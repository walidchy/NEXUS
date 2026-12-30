"""What George has to know before he begins to speak: `backend/nexus/voice/models/george.npz`.

    python george.py <the models folder of an installed NEXUS> [target]

He decides first how a whole sentence is said, and only then makes the sound of it, from the beginning to the end
(`backend/nexus/voice/george.py`). In 44 places the network brings that sound to a common loudness inside: it takes the mean of
every channel over the whole sentence, and how far it moves around it. This script lets him say some hundred sentences, each at
another speed, writes those numbers down, and looks for the best way to tell them from what is known before there is any sound:
how long the sentence is, and what it and its melody are like on average. One sentence in eight is set aside to judge it with.

It needs what NEXUS needs, and half an hour on two cores.
"""

import json
import random
import re
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "backend"), str(HERE.parent / "wake")]
from phrases import ANSWERS

from nexus.application import say
from nexus.application.bus import Bus
from nexus.infrastructure.downloads import Downloads
from nexus.voice import george
from nexus.voice.cutting import Network
from nexus.voice.engine import spoken
from nexus.voice.pronounce import Pronunciation

# So many directions in which sentences differ from each other are kept of what is known, and how much a direction must bring.
DIRECTIONS, RIDGE = 24, 0.1
_FILLED = {
    "name": "Notepad",
    "app": "Chrome",
    "where": "YouTube",
    "names": "Notes, Budget and Photos",
    "count": "twelve",
}


def sentences() -> list[str]:
    """What NEXUS says by itself, and what a model answers: single sentences, and some that belong together."""
    own = []
    for table in vars(say).values():
        for row in table.values() if isinstance(table, dict) else ():
            if isinstance(row, tuple) and row and isinstance(row[0], str):
                own.append(re.sub(r"\{(\w+)[^}]*\}", lambda found: _FILLED.get(found[1], "three"), row[0]))
    written = [*(HERE / "answers.txt").read_text(encoding="utf-8").splitlines(), *ANSWERS["en"]]
    own = sorted({line for line in own if 3 < len(line) < 200 and "{" not in line})
    chance = random.Random(7)
    chance.shuffle(own)
    return [*written, *own[:260]]


def numbers(folder: Path) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray, list[int]]:
    """For every sentence its length, what is known before its sound, and the numbers that are looked for."""
    import onnxruntime

    parts = Downloads(folder, Bus())
    home = parts.path("george")
    whole = Network((home / "onnx" / "model_quantized.onnx").read_bytes())
    names = [name for name in whole.values if "/generator/" in name and re.search(r"/ReduceMean(_2)?_output_0$", name)]
    known = [george.SAID, george.MELODY]
    session = onnxruntime.InferenceSession(whole.between([], [*known, *names]), providers=["CPUExecutionProvider"])
    signs = json.loads((home / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
    voice = np.fromfile(home / "voices" / "bm_george.bin", np.float32).reshape(-1, 1, 256)
    pronounce = Pronunciation(parts.path("english-words") / "lexicon-gb-en.txt")
    chance, began = random.Random(3), time.time()
    lengths, seen, found, sizes = [], [], [], []
    for line in sentences():
        for part in george.in_breaths(pronounce(spoken(line, "en"))):
            read = [signs[sign] for sign in part if sign in signs]
            # Half of them as he speaks when nobody changed it, the others from very slowly to very fast.
            speed = 1.0 if chance.random() < 0.5 else chance.uniform(0.6, 1.8)
            said, melody, *values = session.run(
                None,
                {
                    "input_ids": np.array([[0, *read, 0]], np.int64),
                    "style": voice[min(len(read), len(voice) - 1)],
                    "speed": np.array([speed], np.float32),
                },
            )
            lengths.append(said.shape[2])
            seen.append(george.summary(said, melody))
            found.append(np.concatenate([np.asarray(value, np.float32).reshape(-1) for value in values]))
            sizes = [value.size for value in values]
    print(f"{len(lengths)} sentences of {min(lengths)} to {max(lengths)} steps, {time.time() - began:.0f} s")
    return names, np.array(lengths), np.stack(seen), np.stack(found), sizes


def fitted(
    names: list[str], lengths: np.ndarray, seen: np.ndarray, found: np.ndarray, sizes: list[int]
) -> dict[str, np.ndarray]:
    squares = np.array(["ReduceMean_2" in name for name in names])
    square = np.repeat(squares, sizes)
    mean, spread = seen.mean(0), seen.std(0) + 1e-6
    turn = np.linalg.svd((seen - mean) / spread, full_matrices=False)[2][:DIRECTIONS].T
    # How far something moves is never below nothing, and is told as a power. Each mean counts by how large it is.
    scale = np.where(square, 1, np.abs(found).mean(0) + 1e-6)
    wanted = np.where(square, np.log(np.maximum(found, 1e-8)), found / scale)
    known = np.stack(
        [george.known(size, (row - mean) / spread @ turn) for size, row in zip(lengths, seen, strict=True)]
    )
    small = RIDGE * np.diag([0.0, *[1.0] * (known.shape[1] - 1)])
    fit = np.linalg.solve(known.T @ known + small, known.T @ wanted)
    return {
        "names": np.array(names),
        "sizes": np.array(sizes),
        "squares": squares,
        "mean": mean.astype(np.float32),
        "spread": spread.astype(np.float32),
        "turn": turn.astype(np.float16),
        "scale": scale.astype(np.float32),
        "fit": fit.astype(np.float16),
    }


def main() -> None:
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE.parents[1] / "backend/nexus/voice/models/george.npz"
    names, lengths, seen, found, sizes = numbers(Path(sys.argv[1]))
    aside = np.random.default_rng(0).permutation(len(lengths)) < len(lengths) // 8
    judged = fitted(names, lengths[~aside], seen[~aside], found[~aside], sizes)
    np.savez_compressed(target, **judged)
    loudness = george.Loudness(target)
    square = np.repeat(judged["squares"], sizes)
    left = np.stack([loudness.numbers(size, row) for size, row in zip(lengths[aside], seen[aside], strict=True)])
    true = np.where(square, np.log(np.maximum(found[aside], 1e-8)), found[aside] / judged["scale"])
    told = np.where(square, np.log(np.maximum(left, 1e-8)), left / judged["scale"])
    usual = np.where(square, np.log(np.maximum(found[~aside], 1e-8)), found[~aside] / judged["scale"]).mean(0)
    print(f"Left of the difference between sentences: {((true - told) ** 2).mean() / ((true - usual) ** 2).mean():.3f}")
    np.savez_compressed(target, **fitted(names, lengths, seen, found, sizes))
    print(f"{target}: {target.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    main()
