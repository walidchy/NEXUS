"""The Linux host: what it claims about the desktop is what the desktop answered."""

import sys
import time
from pathlib import Path

import pytest

from nexus.infrastructure.hosts.base import HostError

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="This starts the opener of a Linux desktop")


def _opener(folder: Path, body: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A stand-in for xdg-open, first on the path."""
    script = folder / "xdg-open"
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder), prepend=":")


async def test_a_folder_is_not_called_open_when_the_desktop_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nexus.infrastructure.hosts.linux import LinuxHost

    # 3 is what xdg-open answers on a machine without a desktop: a tool it needs was not found.
    _opener(tmp_path, "exit 3", monkeypatch)
    with pytest.raises(HostError, match="No file manager"):
        await LinuxHost().open_path(tmp_path)


async def test_a_folder_is_open_when_the_desktop_took_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nexus.infrastructure.hosts.linux import LinuxHost

    _opener(tmp_path, f'printf %s "$1" > "{tmp_path}/asked"', monkeypatch)
    await LinuxHost().open_path(tmp_path)
    assert (tmp_path / "asked").read_text(encoding="utf-8") == str(tmp_path)


async def test_a_file_manager_that_stays_in_front_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nexus.infrastructure.hosts import linux

    monkeypatch.setattr(linux, "_OPENER_ANSWERS_WITHIN", 0.2)
    _opener(tmp_path, "exec sleep 5", monkeypatch)
    began = time.monotonic()
    await linux.LinuxHost().open_path(tmp_path)
    assert time.monotonic() - began < 2
