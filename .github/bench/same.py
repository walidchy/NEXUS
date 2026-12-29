"""Whether the hearing writes the same on every computer. python same.py DATA <models> file.wav ..."""

import sys
from pathlib import Path

sys.path[:0] = ["backend", "scripts/wake"]

import called
import numpy as np
from nexus.infrastructure.sound import RATE

data, models = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
called._begin(data, models, called.MODELS)
is_call = called.is_call


def told(text: str, sure: float) -> bool:
    print(f"      {sure:.3f} {is_call(text, sure)!s:5} {text}")
    return is_call(text, sure)


called.is_call = told
for name in sys.argv[3:]:
    path = data / name
    print(name)
    for one in called._hearing.follow(np.concatenate([called.recording(path), np.zeros(RATE // 2, np.int16)])):
        print(f"   woke at {one.second:.0f} s: {one.phrase} {one.score} {one.said}")
