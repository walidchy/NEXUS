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
        "Somebody speaks",
        "End of a sentence",
        "Cost of waiting for a call",
        "Its own voice taken away",
        "Sound system",
        "Microphone",
        "Phone Link",
        "Tools and time zones",
        "Calendar and mail",
        "Picture of a window",
        "Other programs",
    ]
    for name in (
        "Speech library",
        "Sound to numbers",
        "Two claps",
        "Wake phrases",
        "Somebody speaks",
        "End of a sentence",
    ):
        assert found[name].fine, found[name].detail
        assert found[name].needed
    assert "hey_jarvis, wake_up_jarvis, hey_nexus, fi9_jarvis" in found["Wake phrases"].detail
    # Measured here and now, on whatever runs this. Waiting for a call must cost far less than one core.
    cost = found["Cost of waiting for a call"]
    assert cost.fine and not cost.needed, cost.detail
    assert float(cost.detail.split("which is ")[1].split("%")[0]) < 50
    own = found["Its own voice taken away"]
    assert own.fine and own.needed, own.detail
    assert int(own.detail.split(" dB")[0]) >= 20 and "one processor core while it speaks" in own.detail
    assert found["Phone Link"].fine and found["Phone Link"].needed, found["Phone Link"].detail
    assert "10 files of the page" in found["Phone Link"].detail
    assert found["Calendar and mail"].fine and found["Calendar and mail"].needed, found["Calendar and mail"].detail
    assert found["Picture of a window"].fine and found["Picture of a window"].needed, found[
        "Picture of a window"
    ].detail
    # A computer may have no microphone. That is said, and it is not a fault of the program.
    assert not found["Microphone"].needed
    assert found["Sound system"].needed == (sys.platform != "linux")
    assert found["Other programs"].fine or sys.platform == "linux", found["Other programs"].detail


def test_a_detector_left_out_of_the_build_fails_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(selftest, "MODELS", tmp_path)
    found = {check.name: check for check in selftest.run()}
    assert not found["Sound to numbers"].fine
    assert not found["Two claps"].fine
    assert "not part of this build" in found["Two claps"].detail
    assert not found["Wake phrases"].fine
    assert "not part of this build" in found["End of a sentence"].detail
    assert not found["Cost of waiting for a call"].fine
    assert not found["Its own voice taken away"].fine
    answer = CliRunner().invoke(app, ["selftest"])
    assert answer.exit_code == 1


def test_the_command_passes_when_every_needed_part_works() -> None:
    answer = CliRunner().invoke(app, ["selftest"])
    assert answer.exit_code == 0, answer.output
    assert "Two claps" in answer.output


def test_the_installer_carries_every_file_that_lives_beside_the_code() -> None:
    """PyInstaller copies only the kinds of file it is told about. A new kind must be named there."""
    spec = (BACKEND / "packaging" / "nexus.spec").read_text(encoding="utf-8")
    kinds = re.search(r"kinds = \[([^\]]+)\]", spec)
    assert kinds is not None
    carried = {f".{kind}" for kind in re.findall(r'"(\w+)"', kinds[1])}
    beside = {
        path.suffix for path in (BACKEND / "nexus").rglob("*") if path.is_file() and "__pycache__" not in path.parts
    }
    assert beside - {".pyc"} <= carried, f"not in the installer: {sorted(beside - carried)}"


def test_a_page_left_out_of_the_build_fails_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nexus.phone import door

    monkeypatch.setattr(door, "PAGE", tmp_path)
    found = {check.name: check for check in selftest.run()}
    assert not found["Phone Link"].fine and found["Phone Link"].needed
    assert CliRunner().invoke(app, ["selftest"]).exit_code == 1
