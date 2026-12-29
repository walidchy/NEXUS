"""The same measurements for NEXUS 0.8, on the same calls and hours: its detectors at once from 0.8, and a hearing that is not told to expect a name.
python before.py calls|hours|quiet|more|near|breath DATA MODELS OLD_DETECTORS"""
import re, sys
from pathlib import Path
sys.path.insert(0, "scripts/wake"); sys.path.insert(0, "backend")
import called
from nexus.voice import assistant, engine, hearing
def levels(heads, phrases, hears=""):
    return {name: 0.8 for head in heads for name in head.names if name in phrases}
def is_call(text, sure=0.0):
    for sentence in re.split(r"[.!?…]+", text):
        words = [engine.fold(word) for word in re.findall(r"[^\W_]+", sentence)]
        name = engine._name_at(words)
        if name and all(word in engine._CALLING for word in words[: name[0]]): return True
    return False
def load(self):
    if self._recogniser is None:
        import sherpa_onnx
        folder = self._downloads.path("parakeet")
        self._recogniser = sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(folder / "encoder.int8.onnx"), decoder=str(folder / "decoder.int8.onnx"), joiner=str(folder / "joiner.int8.onnx"), tokens=str(folder / "tokens.txt"), num_threads=2, model_type="nemo_transducer")
hearing.Parakeet.load, hearing.Parakeet._NAMES = load, None
assistant.levels, called.is_call = levels, is_call
assistant.stands_alone = lambda past: True
assistant.worth_reading = lambda heard, now, read_at: not (len(read_at) == assistant._LOOKS and now - read_at[0] < assistant._LOOKS_IN)
what, data, models, old = sys.argv[1], *map(Path, sys.argv[2:5])
if what == "calls": called.calls(data, models, old); called.calls(data, models, old, phrases=called.ASKED_FOR)
elif what == "quiet": called.calls(data, models, old, (-10.0, -20.0, -30.0))
elif what == "near": called.near(data, models, old)
elif what == "breath": called.breath(data, models, old)
elif what in ("more", "last"): called.hours(data, models, old, sets={name: f"{what}-test/{folder}" for name, folder in called.ANOTHER_DAY.items()})
else: called.hours(data, models, old); called.hours(data, models, old, phrases=called.ASKED_FOR)
