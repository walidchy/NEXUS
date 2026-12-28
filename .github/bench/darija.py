"""The hearing for Darija behind the detectors, by the rules of NEXUS: told of the name when the detector was sure, or not.
python darija.py told|plain calls|first|second DATA MODELS"""
import sys
from pathlib import Path
sys.path.insert(0, "scripts/wake"); sys.path.insert(0, "backend")
import called
from nexus.voice import assistant
way, what, data, models = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve(), Path(sys.argv[4]).resolve()
if way == "plain":
    assistant.expected = lambda heard: ""
print(way, what, flush=True)
if what == "calls":
    called.calls(data, models, called.MODELS, hears="darija")
elif what == "first":
    called.hours(data, models, called.MODELS, hears="darija")
else:
    called.hours(data, models, called.MODELS, sets={n: f"more-test/{f}" for n, f in called.ANOTHER_DAY.items()}, hears="darija")
# Two of these hearings at a time: each is a program of its own.
