"""What the hearing for Darija writes of every moment in which a detector is not sure, told of its name and not told.
python darija.py MODELS OUT.json DATA what ...     what: a folder below DATA, or said:quiet, said:noisy"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, "scripts/wake"); sys.path.insert(0, "backend")
from hear import Room, recording
from nexus.application.bus import Bus
from nexus.infrastructure.downloads import Downloads
from nexus.infrastructure.sound import BLOCK, RATE
from nexus.voice import assistant
from nexus.voice.hearing import Fihria
from nexus.voice.wake import Ears, Head, Listener, MODELS
import called
from collections import deque
def begin(models):
    global L, F
    known = [Head.load(MODELS / n) for n in ("wake.npz", "fi9.npz")]
    sure = assistant.levels(known, called.PHRASES); L = Listener(Ears(), known, sure, dict.fromkeys(sure, 0.2)); F = Fihria(Downloads(Path(models).resolve(), Bus()))
def follow(sound):
    L.forget(); past = deque(maxlen=assistant._PAST); out = []
    for b in range(0, len(sound) - BLOCK + 1, BLOCK):
        past.append(sound[b : b + BLOCK]); h = L.hear(past[-1])
        if h:
            x = np.concatenate(past).astype(np.float32) / 32768
            out.append(dict(phrase=h.phrase, score=round(float(h.score), 3), sure=h.sure, plain="" if h.sure else F.read(x, ""), told="" if h.sure else F.read(x, "Jarvis")))
    return out
def hours(job):
    folder, paths = job
    return [dict(where=folder, file=Path(p).name, looks=got) for p in paths if (got := follow(np.concatenate([recording(Path(p)), np.zeros(RATE // 2, np.int16)])))]
def call(job):
    data, index, quiet = job
    if called._said is None:
        from apart import Said
        d = Path(data); called._said = Said(*sorted((d / "said").glob("voices-*.npz")), *sorted((d / "said-fi9").glob("voices-*.npz"))); called._room.extend(called._noises(d))
    room = Room(called._room[0], called._room[1], seed=index); y, _ = room.place(called._said.raw(index), clean=quiet)
    still = np.random.default_rng(index).normal(0, max(1.0, float(np.std(y[: RATE // 2]))), int(1.2 * RATE)); r = called._said.rows[index]
    return dict(phrase=r["phrase"], who=called.who(r), quiet=quiet, looks=follow(np.concatenate([y, np.clip(still, -32768, 32767).astype(np.int16)])))
if __name__ == "__main__":
    models, out, data, *whats = sys.argv[1:]; res = dict(looks=[], calls=[])
    with Pool(2, begin, (models,)) as p:
        for what in whats:
            if what.startswith("said:"):
                rows = [i for (_, w), some in sorted(called.chosen(Path(data)).items()) if w in ("fr", "ar") for i in some[:70]]
                res["calls"] += p.map(call, [(data, i, what == "said:quiet") for i in rows], 4)
            else:
                paths = sorted(map(str, (Path(data) / what).rglob("*.wav"))); res["looks"] += [x for part in p.map(hours, [(what, paths[k::24]) for k in range(24)], 1) for x in part]
            print(what, "done", flush=True)
    json.dump(res, open(out, "w"), ensure_ascii=False)
