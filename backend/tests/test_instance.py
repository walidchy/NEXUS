"""One NEXUS at a time. Two would open the microphone twice and answer with two voices."""

import json
from pathlib import Path

from typer.testing import CliRunner

from nexus.cli import ALREADY_RUNNING, app, only_one
from nexus.settings import Paths


def test_the_data_folder_is_held_by_one_nexus_until_it_ends(tmp_path: Path) -> None:
    first = only_one(tmp_path)
    assert first is not None
    assert only_one(tmp_path) is None
    first.close()
    again = only_one(tmp_path)
    assert again is not None, "what a process held is free the moment it is gone"
    again.close()


def test_a_second_service_says_why_it_does_not_start(tmp_path: Path) -> None:
    held = only_one(Paths(tmp_path).data)
    assert held is not None
    try:
        typed = CliRunner().invoke(app, ["serve", "--home", str(tmp_path)])
        assert typed.exit_code == 3 and "already running" in " ".join(typed.output.split())
        # Started by the window, it answers in the one line the window reads, so that the window can say it.
        by_window = CliRunner().invoke(app, ["serve", "--home", str(tmp_path), "--with-window"])
        assert by_window.exit_code == 3 and json.loads(by_window.output) == {"refused": ALREADY_RUNNING}
    finally:
        held.close()
