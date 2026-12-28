"""How fast the model on this computer writes and reads with each number of threads, and what that costs the processor.

    python scripts/threads.py <folder with the models> [--threads 2,4,6] [--rounds 3] [--out threads.json]

The engine is started the way NEXUS starts it, and only the number of threads is another one each time. Every number of
threads gets its turn before the first one comes again, so that a computer that grows warm slows all of them down alike.
`python scripts/packs.py <folder> mind-quick` fetches the engine and the model.
"""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

from nexus.application.bus import Bus
from nexus.infrastructure import hardware
from nexus.infrastructure.downloads import PACKS, Downloads
from nexus.infrastructure.leash import Leash
from nexus.infrastructure.llama import Engine, launch

READS = 600
WRITES = 96
TEXT = Path(__file__).parents[1] / "docs" / "SECURITY.md"


def ready(engine: Engine) -> None:
    for _ in range(600):
        if not engine.alive:
            raise SystemExit("The engine stopped while it was loading.")
        try:
            if httpx.get(f"{engine.address}/health", timeout=2, trust_env=False).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise SystemExit("The engine took too long to load.")


def ask(engine: Engine, path: str, **body: Any) -> dict[str, Any]:
    answer = httpx.post(f"{engine.address}{path}", json=body, headers=engine.headers, timeout=600, trust_env=False)
    answer.raise_for_status()
    found: dict[str, Any] = answer.json()
    return found


def work(engine: Engine, prompt: list[int], writes: int) -> tuple[dict[str, float], float]:
    """One request, and how many threads of the processor it kept busy."""
    process = psutil.Process(engine.process.pid)
    before, began = sum(process.cpu_times()[:2]), time.monotonic()
    said = ask(
        engine, "/completion", prompt=prompt, n_predict=writes, ignore_eos=True, cache_prompt=False, temperature=0
    )
    busy = (sum(process.cpu_times()[:2]) - before) / (time.monotonic() - began)
    return said["timings"], busy


def main() -> None:
    asked = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    asked.add_argument("folder", type=Path)
    asked.add_argument("--model", default="mind-quick", choices=[pack for pack in PACKS if pack.startswith("mind")])
    asked.add_argument("--threads", default="", help="which numbers to try; every one up to that of the processor")
    asked.add_argument("--rounds", type=int, default=3)
    asked.add_argument("--out", type=Path)
    given = asked.parse_args()
    downloads = Downloads(given.folder.resolve(), Bus())
    folder, weights = downloads.path("engine"), downloads.path(PACKS[given.model].parts[1])
    everything = psutil.cpu_count() or 1
    counts = [int(one) for one in given.threads.split(",") if one] or list(range(1, everything + 1))
    words = TEXT.read_text(encoding="utf-8")
    leash, runs = Leash(), {count: list[dict[str, float]]() for count in counts}
    for _ in range(given.rounds):
        for count in counts:
            engine = launch(folder, leash, weights, 8192, "--threads", str(count), "--threads-batch", str(count))
            try:
                ready(engine)
                tokens = ask(engine, "/tokenize", content=words)["tokens"]
                work(engine, tokens[-40:], 4)  # the first request also brings the model in from the disk
                read, reading = work(engine, tokens[:READS], 1)
                wrote, writing = work(engine, tokens[:20], WRITES)
            finally:
                engine.stop()
            runs[count].append(
                {
                    "reads": read["prompt_per_second"],
                    "reading_keeps_busy": reading,
                    "writes": wrote["predicted_per_second"],
                    "writing_keeps_busy": writing,
                }
            )
            print(count, {key: round(value, 1) for key, value in runs[count][-1].items()}, flush=True)
    made = hardware.made_of()
    middle = {
        count: {key: round(statistics.median(run[key] for run in found), 2) for key in found[0]}
        for count, found in runs.items()
    }
    print(f"\n{made['processor']}, {made['cores']} cores, {made['threads']} threads, {weights.name}")
    print("The median of", given.rounds, "rounds. Tokens a second, and threads of the processor that were busy.\n")
    print("| threads | writes | busy | reads | busy |\n| --: | --: | --: | --: | --: |")
    for count, row in middle.items():
        print(
            f"| {count} | {row['writes']:.1f} | {row['writing_keeps_busy']:.1f} "
            f"| {row['reads']:.0f} | {row['reading_keeps_busy']:.1f} |"
        )
    if given.out:
        given.out.write_text(json.dumps({**made, "model": weights.name, "runs": runs}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
