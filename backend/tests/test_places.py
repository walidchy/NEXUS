"""Where the desktop is: the one on the screen, which may be one that OneDrive keeps."""

import sys
from pathlib import Path

import pytest

from nexus.application.instructions import brief, brief_for_a_small_model
from nexus.infrastructure import folders
from nexus.infrastructure.folders import usual_folders
from nexus.security import places as module
from nexus.security.places import Places
from tests.desk import Desk


@pytest.fixture
def cloud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Places:
    """A French Windows whose desktop and documents are kept by OneDrive. An old folder of that name is still there."""
    for name in ("OneDrive/Bureau", "OneDrive/Documents", "Downloads", "Desktop"):
        (tmp_path / name).mkdir(parents=True)
    kept = {"desktop": tmp_path / "OneDrive/Bureau", "documents": tmp_path / "OneDrive/Documents"}
    monkeypatch.setattr(module, "usual_folders", lambda home: usual_folders(home) | kept)
    return Places([], home=tmp_path)


@pytest.mark.parametrize(
    ("said", "where"),
    [
        ("desktop", "OneDrive/Bureau"),
        ("Desktop", "OneDrive/Bureau"),
        ("Desktop/list.txt", "OneDrive/Bureau/list.txt"),
        ("Desktop/Work/a.txt", "OneDrive/Bureau/Work/a.txt"),
        ("Bureau/list.txt", "OneDrive/Bureau/list.txt"),
        ("Documents/notes.txt", "OneDrive/Documents/notes.txt"),
        ("Téléchargements/a.zip", "Downloads/a.zip"),
        ("Downloads/a.zip", "Downloads/a.zip"),
        ("Projects/shop", "Projects/shop"),
    ],
)
def test_the_desktop_on_the_screen_is_meant(cloud: Places, said: str, where: str) -> None:
    wanted = cloud.home / where
    assert cloud.locate(said) == cloud.locate(str(cloud.home / said)) == wanted
    assert cloud.known("desktop") == cloud.home / "OneDrive/Bureau" and cloud.home / "OneDrive/Bureau" in cloud.roots


def test_what_is_there_under_the_name_that_was_said_is_meant(cloud: Places) -> None:
    old = cloud.home / "Desktop" / "old.txt"
    old.write_text("left behind")
    assert cloud.locate("Desktop/old.txt") == old
    (cloud.home / "Images").mkdir()
    assert cloud.locate("Images/a.png") == cloud.home / "Images" / "a.png", "a folder of the user's own"


def test_a_file_is_found_on_it(cloud: Places) -> None:
    (cloud.home / "OneDrive/Bureau/plan.txt").write_text("x")
    assert cloud.named("plan") == [cloud.home / "OneDrive/Bureau/plan.txt"]


async def test_a_command_is_told_where_it_is(desk: Desk) -> None:
    box = desk.nexus.box
    for told in (brief, brief_for_a_small_model):
        assert "For a command" not in told(box)
    box.places.folders["desktop"] = desk.home / "OneDrive" / "Bureau"
    for told in (brief, brief_for_a_small_model):
        assert f"For a command, Desktop is {desk.home / 'OneDrive' / 'Bureau'}." in told(box)


def test_somebody_elses_folder_has_the_plain_ones(tmp_path: Path) -> None:
    assert usual_folders(tmp_path)["desktop"] == tmp_path / "Desktop"


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows knows where they are")
def test_windows_knows_where_they_are() -> None:
    # The tests have a home of their own, so Windows is asked where the one of its user is.
    home = folders._place_of(folders._THE_USER)
    assert home is not None and (home / "AppData").is_dir()
    found = usual_folders(home)
    assert found["desktop"].is_dir() and found["documents"].is_dir() and found["downloads"].name


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other folders")
@pytest.mark.parametrize(
    ("place", "closed"),
    [
        ("/Library/Fonts/some.ttf", True),
        ("/private/etc/hosts", True),
        ("/private/var/db/some", True),
        # What lasts for a moment lies among them, and is the user's.
        ("/private/var/folders/x1/y2z3/T/draft.txt", False),
        ("/private/tmp/draft.txt", False),
    ],
)
def test_the_temporary_folder_of_a_mac_is_none_of_the_system(place: str, closed: bool) -> None:
    assert module._of_the_system(Path(place)) is closed


def test_the_files_of_icloud_lie_among_the_data_of_programs(tmp_path: Path) -> None:
    places = Places([], home=tmp_path)
    icloud = places.home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    assert places.locate(str(icloud / "plan.txt"), change=True) == icloud / "plan.txt"
    for closed in ("Library/Mail/box", "Library/Application Support/Some/x", ".config/x", "Library"):
        with pytest.raises(module.Forbidden, match="private data"):
            places.locate(str(places.home / closed))
    assert places.locate(str(places.home)) == places.home


async def test_a_model_knows_what_is_only_turned_off(desk: Desk) -> None:
    """Asked to write to somebody in a window, it said that it had no way to do that, to a user who had never seen the switch."""
    box = desk.nexus.box
    assert "Turned off in Settings, Advanced: using other programs and seeing the screen." in brief(box)
    desk.nexus.settings.update({"desktop_control": True})
    assert "Turned off in Settings, Advanced: seeing the screen." in brief(box)
    desk.nexus.settings.update({"vision": True})
    assert "Turned off" not in brief(box)
