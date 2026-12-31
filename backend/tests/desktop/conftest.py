"""What every test with real programs starts from: the little program it works in, and NEXUS beside it."""

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from nexus.bootstrap import Nexus, build
from tests.desktop.help import WINDOWS, showing
from tests.fakes import FakeHost

HERE = Path(__file__).parent


@pytest.fixture(scope="session")
def program(tmp_path_factory: pytest.TempPathFactory) -> list[str]:
    """How the program with the forms is started. Windows builds it with what it has, and on a Mac Python shows it."""
    if not WINDOWS:
        return [sys.executable, str(HERE / "forms.py")]
    built = tmp_path_factory.mktemp("program") / "registration.exe"
    subprocess.run(
        [
            "powershell", "-NoProfile", "-Command",
            f"Add-Type -Path '{HERE / 'forms.cs'}' -ReferencedAssemblies System.Windows.Forms,System.Drawing "
            f"-OutputAssembly '{built}' -OutputType WindowsApplication",
        ],
        check=True,
    )  # fmt: skip
    return [str(built)]


@pytest.fixture
def form(program: list[str], tmp_path: Path) -> Iterator[Path]:
    with showing(program, tmp_path, "registration") as folder:
        yield folder


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Nexus]:
    host = FakeHost()
    app = build(tmp_path / "data", host=host, applications=host.applications())
    app.settings.update({"desktop_control": True})
    yield app
    app.database.close()
