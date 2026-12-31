"""Replaces the installed NEXUS by the one in an image, with the lines that the program itself runs for an update.

    python scripts/macos/check_update.py desktop/src-tauri/target/release/bundle/dmg/NEXUS.dmg

The program must be installed, which check_install.py does. Tried are an update that goes well, and one whose image is
broken: then the old one is still there, and starts again.
"""

import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import psutil

APPLICATION = Path("/Applications/NEXUS.app")
MARK = APPLICATION / "Contents/Resources/of the old one"
SHELL = Path(__file__).resolve().parents[2] / "desktop/src-tauri/src/update.rs"


def script() -> str:
    found = re.search(r'const REPLACE: &str = r#"(.*?)"#;', SHELL.read_text(encoding="utf-8"), re.DOTALL)
    if found is None:
        raise SystemExit("The lines for an update are not where they were")
    return found[1]


def until(found: Callable[[], object], seconds: float, problem: str) -> None:
    ends = time.monotonic() + seconds
    while not found():
        if time.monotonic() > ends:
            raise SystemExit(problem)
        time.sleep(0.25)


def running() -> list[psutil.Process]:
    return [one for one in psutil.process_iter(["name"]) if one.info["name"] in {"NEXUS", "nexus-service"}]


def ended() -> None:
    subprocess.run(["osascript", "-e", 'tell application "NEXUS" to quit'], check=False, capture_output=True)
    until(lambda: not running(), 20, "NEXUS did not end")


def replace(image: Path) -> float:
    """What the program does once the user has confirmed it: it starts these lines, and ends."""
    old = subprocess.Popen(["/bin/sleep", "2"])
    began = time.monotonic()
    working = subprocess.Popen(["/bin/sh", "-c", script(), "nexus-update", str(image), str(APPLICATION), str(old.pid)])
    time.sleep(0.5)
    if not MARK.exists():
        raise SystemExit("It was replaced while it was still running")
    old.wait()
    working.wait(180)
    return time.monotonic() - began


def main(image: Path) -> None:
    ended()
    MARK.write_text("old", encoding="utf-8")
    took = replace(image)
    if MARK.exists():
        raise SystemExit("The old program is still there")
    subprocess.run(["codesign", "--verify", "--strict", str(APPLICATION)], check=True)
    until(running, 30, "The new one was not started")
    print(f"Replaced and started again in {took:.0f} s", flush=True)

    ended()
    MARK.write_text("old", encoding="utf-8")
    broken = Path(tempfile.mkdtemp()) / "broken.dmg"
    broken.write_bytes(b"no image")
    replace(broken)
    if not MARK.exists():
        raise SystemExit("A broken image took the program away")
    until(running, 30, "After a broken image the old one was not started again")
    print("With a broken image the old one stays, and starts again", flush=True)

    ended()
    MARK.unlink()
    if left := [one.name for one in APPLICATION.parent.glob("NEXUS.app.*")]:
        raise SystemExit(f"Left behind: {left}")
    print("Nothing was left behind", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
