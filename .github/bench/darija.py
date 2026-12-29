"""The hearing for Darija behind the detectors, by the rules of NEXUS, with one level or another for a call at once.
python darija.py LEVEL calls|first|second|third DATA MODELS. Two of these hearings at a time: each is a program of its own."""
import sys
from pathlib import Path
sys.path.insert(0, "scripts/wake"); sys.path.insert(0, "backend")
import called
from nexus.voice import assistant
level, what, data, models = float(sys.argv[1]), sys.argv[2], Path(sys.argv[3]).resolve(), Path(sys.argv[4]).resolve()
assistant._SURE_WITH["darija"] = level
print(level, what, flush=True)
if what == "calls":
    called.calls(data, models, called.MODELS, hears="darija")
    called.breath(data, models, called.MODELS, hears="darija")
elif what == "first":
    called.hours(data, models, called.MODELS, hears="darija")
else:
    folder = {"second": "more-test", "third": "last-test"}[what]
    called.hours(data, models, called.MODELS, sets={n: f"{folder}/{f}" for n, f in called.ANOTHER_DAY.items()}, hears="darija")
