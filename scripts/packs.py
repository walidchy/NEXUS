"""Fetches optional parts into a folder, with the code and the digests of the program itself.

    python scripts/packs.py <folder> <pack> [<pack> ...]        for example: models ears-darija voice
"""

import asyncio
import sys
import time
from pathlib import Path

from nexus.application.bus import Bus
from nexus.infrastructure.downloads import PACKS, Downloads


async def fetch(folder: Path, packs: list[str]) -> bool:
    downloads = Downloads(folder, Bus())
    for pack in packs:
        began, state = time.monotonic(), downloads.start(pack)
        while state.state in {"downloading", "unpacking"}:
            await asyncio.sleep(0.5)  # noqa: ASYNC110 - the state is what tells that it has ended
        print(f"{pack}: {state.state}, {state.total / 1e6:.0f} MB in {time.monotonic() - began:.0f} s", state.error or "")
        if state.state != "ready":
            return False
    return True


if __name__ == "__main__":
    if len(sys.argv) < 3 or not set(sys.argv[2:]) <= set(PACKS):
        sys.exit(f"{__doc__}\nPacks: {', '.join(PACKS)}")
    sys.exit(0 if asyncio.run(fetch(Path(sys.argv[1]).resolve(), sys.argv[2:])) else 1)
