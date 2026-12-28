"""One take of each call by the voices that teach, in French, Arabic and English with an accent. python say.py VOICES OUT part/parts"""
import sys; sys.path.insert(0, "scripts/wake")
import random
from dataclasses import replace
from pathlib import Path
import speak
some = random.Random(5)
def few(folder):
    for one in speak.speakers(folder):
        if one.test or one.language not in ("fr", "ar", "en"): continue
        if one.accent or one.language == "en":
            if some.random() < 0.08: yield replace(one, takes=1, others=0)
        else: yield replace(one, takes=1 if one.voice in (speak.MIXED,) or one.voice.startswith("kokoro") else 6, others=0)
speak.over_nexus = few
speak.OVER = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
part, parts = map(int, sys.argv[3].split("/"))
speak.main(Path(sys.argv[1]), Path(sys.argv[2]), part, parts, "over")
