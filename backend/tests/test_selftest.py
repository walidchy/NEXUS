"""The voice in the built program: what passes every test of the source and fails on the user's computer."""

import re
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nexus.cli import app
from nexus.voice import selftest

BACKEND = Path(__file__).resolve().parents[1]


def test_the_detectors_work_on_sound_made_here() -> None:
    found = {check.name: check for check in selftest.run()}
    assert list(found) == [
        "Speech library",
        "Sound to numbers",
        "Two claps",
        "Wake phrases",
        "Sound system",
        "Microphone",
    ]
    for name in ("Speech library", "Sound to numbers", "Two claps"):
        assert found[name].fine, found[name].detail
        assert found[name].needed
    # A build may come without the phrase detector, and a computer without a microphone. Both are said, not failed.
    assert not found["Wake phrases"].needed
    assert not found["Microphone"].needed
    assert found["Sound system"].needed == (sys.platform == "win32")


def test_a_detector_left_out_of_the_build_fails_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selftest, "MODELS", tmp_path)
    found = {check.name: check for check in selftest.run()}
    assert not found["Sound to numbers"].fine
    assert not found["Two claps"].fine
    assert "not part of this build" in found["Two claps"].detail
    answer = CliRunner().invoke(app, ["selftest"])
    assert answer.exit_code == 1


def test_the_command_passes_when_every_needed_part_works() -> None:
    answer = CliRunner().invoke(app, ["selftest"])
    assert answer.exit_code == 0, answer.output
    assert "Two claps" in answer.output


def test_the_installer_carries_every_file_that_lives_beside_the_code() -> None:
    """PyInstaller copies only the kinds of file it is told about. A new kind must be named there."""
    spec = (BACKEND / "packaging" / "nexus.spec").read_text(encoding="utf-8")
    carried = set(re.findall(r'"\*\*/\*(\.\w+)"', spec))
    beside = {
        path.suffix for path in (BACKEND / "nexus").rglob("*") if path.is_file() and "__pycache__" not in path.parts
    }
    assert beside - {".pyc"} <= carried, f"not in the installer: {sorted(beside - carried)}"
