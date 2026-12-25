"""Joins what hear.py made of the parts of speak.py into the one set train.py reads.

python join.py <calls-0.npz> <calls-1.npz> ... <calls.npz>
"""

import json
import sys
from pathlib import Path

import numpy as np

if __name__ == "__main__":
    parts, target = [Path(name) for name in sys.argv[1:-1]], Path(sys.argv[-1])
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
