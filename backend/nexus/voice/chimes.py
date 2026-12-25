"""Two short sounds of NEXUS: awake, and at rest. They are computed here, from a few sine waves."""

from typing import Any

import numpy as np

RATE = 44_100
Wave = np.ndarray[Any, np.dtype[np.float32]]


def _note(hertz: float, seconds: float, begin: float, length: float) -> np.ndarray[Any, Any]:
    time = np.arange(int(length * RATE)) / RATE - begin
    shape = np.clip(time / 0.008, 0, 1) * np.exp(-np.maximum(time, 0) / seconds) * (time >= 0)
    # A soft bell: the overtones fade sooner than the note.
    tones = ((1, 1.0, 1.0), (2.0, 0.28, 0.5), (3.01, 0.1, 0.3))
    waves = [
        part * np.exp(-np.maximum(time, 0) / (seconds * hold)) * np.sin(2 * np.pi * hertz * n * time)
        for n, part, hold in tones
    ]
    return np.asarray(sum(waves) * shape)


def _chime(notes: tuple[tuple[float, float], ...], length: float) -> Wave:
    sound = sum(_note(hertz, 0.09, begin, length) for hertz, begin in notes)
    end = np.clip((length - np.arange(int(length * RATE)) / RATE) / 0.05, 0, 1)
    sound = np.asarray(sound) * end
    return np.asarray(sound / np.abs(sound).max() * 0.6, np.float32)


WAKE = _chime(((587.33, 0.0), (880.0, 0.085)), 0.42)
SLEEP = _chime(((659.26, 0.0), (440.0, 0.1)), 0.46)
