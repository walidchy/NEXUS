"""Joins what hear.py made of the parts of speak.py into the one set train.py reads, or several heads into one.

python join.py <calls-0.npz> <calls-1.npz> ... <calls.npz>
python join.py <head-0.npz> <head-1.npz> ... <wake.npz>      the same phrases, learned with another seed each
"""

import json
import sys
from pathlib import Path

import numpy as np



def several(parts: list[Path], target: Path) -> None:
    """Heads that learned apart from each other, as one that says what they say on average (`nexus.voice.wake.Head`)."""
    stores = [dict(np.load(part)) for part in parts]
    first, names = stores[0], [name for name in stores[0] if name[0] in "wb" and name[1:].isdigit()]
    for store in stores[1:]:
        assert list(store["names"]) == list(first["names"])
        # Each has its own idea of what is ordinary. It becomes part of its first table, so that they can share one.
        store["b0"] = store["b0"] + ((first["mean"] - store["mean"]) / store["scale"]).reshape(-1) @ store["w0"]
        store["w0"] = store["w0"] * (first["scale"] / store["scale"]).reshape(-1, 1)
    tables = {name: np.stack([store[name] for store in stores]) for name in names}
    whole = {name: table if name[0] == "w" else table[:, None] for name, table in tables.items()}
    np.savez_compressed(target, names=first["names"], mean=first["mean"], scale=first["scale"], **{name: table.astype(np.float16) for name, table in whole.items()})
    print(target.name, len(parts), "heads,", target.stat().st_size // 1000, "kB")


if __name__ == "__main__":
    parts, target = [Path(name) for name in sys.argv[1:-1]], Path(sys.argv[-1])
    if "names" in np.load(parts[0]).files:
        several(parts, target)
        sys.exit()
    rows: list[dict[str, object]] = []
    kept: dict[str, list[np.ndarray]] = {
        name: [] for name in ("calls", "call_row", "call_clean", "others", "other_row")
    }
    for part in parts:
        store, mine = np.load(part), json.loads(part.with_suffix(".json").read_text())
        kept["calls"].append(store["calls"])
        kept["call_clean"].append(store["call_clean"])
        kept["others"].append(store["others"])
        # A row is known by its place in the list, so each part begins where the one before it ends.
        kept["call_row"].append(store["call_row"] + len(rows))
        kept["other_row"].append(store["other_row"] + len(rows))
        rows += mine
    np.savez(target, **{name: np.concatenate(pieces) for name, pieces in kept.items()})
    target.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False))
    print(
        len(rows),
        "rows,",
        sum(map(len, kept["calls"])),
        "windows with a call,",
        sum(map(len, kept["others"])),
        "steps of near misses",
    )
