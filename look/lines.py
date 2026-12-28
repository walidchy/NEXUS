"""Opens the microphone as NEXUS does, claps into it, and says what came through each of its two lines."""
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, "backend")
from nexus.infrastructure.sound import BLOCK, RATE, SystemMicrophone, _in_wasapi
from nexus.voice.claps import Claps

print("PortAudio", sd.get_portaudio_version())
for number, device in enumerate(sd.query_devices()):
    api = sd.query_hostapis(device["hostapi"])["name"]
    print(number, api, "|", device["name"], "| in", device["max_input_channels"], "out", device["max_output_channels"], device["default_samplerate"])
print("default system:", sd.query_hostapis(sd.default.hostapi)["name"], "| in WASAPI the usual microphone is", _in_wasapi(sd, ""))

hands = np.load("backend/tests/sounds/sudden.npz")
def clapping(person: str, gap: float = 0.32, loud: float = 0.6) -> np.ndarray:
    sound, clap = np.zeros(int(3.2 * RATE)), hands[person].astype(np.float64)
    for n in range(2):
        begin = int((1.2 + n * gap) * RATE)
        sound[begin : begin + len(clap)] += clap * loud
    return np.clip(sound / 32768, -1, 1).astype(np.float32)

for device in ("", SystemMicrophone().devices()[-1]):
    microphone, cleaned, plain = SystemMicrophone(), [], []
    there = microphone.open(device, cleaned.append, lambda: print("LOST"), plain.append)
    print(f"\n{device or 'the usual one'}: a second line {there}")
    time.sleep(1.0)
    for person in ("laptop", "fast", "kitchen", "studio"):
        cleaned.clear(), plain.clear()
        sd.play(clapping(person), RATE)
        time.sleep(4.0)
        sd.stop()
        told = []
        for name, blocks in (("cleaned", cleaned), ("plain", plain)):
            if not blocks:
                told.append(f"{name}: nothing")
                continue
            sound, claps = np.concatenate(blocks), Claps()
            woke = sum(claps.hear(sound[at : at + BLOCK]) for at in range(0, len(sound), BLOCK))
            loudest = 20 * np.log10(np.abs(sound).max() / 32768 + 1e-6)
            told.append(f"{name}: {len(blocks)} blocks of {len(blocks[0])}, loudest {loudest:.0f} dB, two claps heard {woke} times")
        print(f"  claps by “{person}”:", " | ".join(told), flush=True)
    microphone.close()
