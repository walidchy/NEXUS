"""What only Windows has: folders that OneDrive keeps, its errors, and the settings of its new Notepad.

It moves the real mouse and keyboard, so it runs only where that is expected.
"""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from evals.real import signed_in
from evals.run import one
from nexus.bootstrap import Nexus
from nexus.infrastructure.hands import current_hands
from tests.desktop.help import at_work_in, on_windows, pressing, showing
from tests.fakes import ScriptedModel

pytestmark = on_windows


# Windows keeps the first answer it has given to a program, and the tests before this one had a pretend user. So a program
# of its own asks here.
ASKS = r"""
import os
from pathlib import Path
from nexus.infrastructure.hands import current_hands
hands, home = current_hands(), Path(os.path.realpath(Path.home()))
print(*(hands.folder(name, home) for name in ("Desktop", "Documents", "Music")), sep="\n")
"""


def test_windows_knows_where_the_desktop_is(tmp_path: Path) -> None:
    """With OneDrive it is not the folder of that name. The machines of GitHub have none, so only the question is tried."""
    asked = "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('MyDocuments')"
    with signed_in():
        windows, nexus = (
            subprocess.run(words, capture_output=True, text=True, check=True).stdout.split("\n")
            for words in (["powershell", "-NoProfile", "-Command", asked], [sys.executable, "-c", ASKS])
        )
    assert [line.strip() for line in nexus[:3]] == [*(line.strip() for line in windows[:2]), "None"]
    assert current_hands().folder("Desktop", tmp_path) is None, "a pretend user has pretend folders"


async def test_a_window_that_has_no_answer_for_a_moment_is_asked_again(
    form: Path, desk: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While a page was being closed, Windows answered for a control that was gone with an error, and the order failed."""
    hands = desk.box.hands
    window, read, times = hands.target("Registration"), hands._controls, []  # type: ignore[attr-defined]

    def once_gone(of: int) -> object:
        times.append(of)
        if len(times) == 1:
            raise OSError(-2147220991, "An event was unable to invoke any of the subscribers")
        return read(of)

    monkeypatch.setattr(hands, "_controls", once_gone)
    assert "Full name" in {control.name for control in hands.controls(window.id)}
    assert len(times) == 2


def test_a_picture_of_a_window_is_taken_while_another_one_lies_over_it(
    program: list[str], form: Path, desk: Nexus
) -> None:
    """What is read from the screen is the window behind NEXUS, and not NEXUS."""
    hands = desk.box.hands
    window = hands.target("Registration")
    drawn = hands.picture(window.id)
    assert drawn is not None
    alone = drawn.points
    assert alone.shape[2] == 3 and alone.shape[0] > 50 and alone.std() > 0
    # Another window of the same size comes up in the same place.
    with showing(program, form, "binder"):
        import ctypes
        from ctypes import wintypes

        user32, place = ctypes.windll.user32, wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(window.id), ctypes.byref(place))
        over = [other for other in hands.windows() if "Binder" in other.title]
        assert over, [other.title for other in hands.windows()]
        for other in over:
            user32.SetWindowPos(wintypes.HWND(other.id), None, place.left, place.top, 0, 0, 0x0001)  # keeps its size
        time.sleep(0.5)
        assert hands.target().id != window.id
        covered = hands.picture(window.id)
    assert covered is not None and covered.points.shape == alone.shape
    assert (covered.points == alone).mean() > 0.98


def test_a_window_comes_in_front_of_the_start_menu_and_of_the_one_before(program: list[str], form: Path) -> None:
    """While the menu closed, the window before came up again and lay over the one that NEXUS had brought."""
    import ctypes

    hands, user32 = current_hands(), ctypes.windll.user32
    window = hands.target("Registration")
    with showing(program, form, "binder"):
        before = next(other for other in hands.windows() if "Binder" in other.title)
        hands.show(before.id, "focus")
        for way in (0, 2):
            user32.keybd_event(0x5B, 0, way, 0)  # the Windows key
        until = time.monotonic() + 5
        while user32.GetForegroundWindow() == before.id and time.monotonic() < until:
            time.sleep(0.05)
        assert user32.GetForegroundWindow() != before.id, "the Start menu did not open"
        hands.show(window.id, "focus")
        for _ in range(2):  # at once, and still a second later
            assert user32.GetForegroundWindow() == hands.target().id == window.id
            time.sleep(1)


@pytest.mark.skipif(
    sys.platform != "win32" or sys.getwindowsversion().product_type != 1 or sys.getwindowsversion().build < 22000,
    reason="this Notepad comes with Windows 11",
)
async def test_a_setting_that_is_out_of_sight_in_the_notepad_of_windows_11(tmp_path: Path) -> None:
    """Its settings are longer than its window. What is further down is listed, and pressed without scrolling there."""
    model = ScriptedModel(
        [("app.open", {"app": "Notepad"})],
        [("window.read", {"app": "Notepad"})],
        pressing("Settings"),
        pressing("Spell check", "(on, further down)"),
        pressing("Spell check", "(off"),  # it has come into sight
        [("window.write", {"field": "Opening files", "lines": ["Open in a new window"]})],
        [("window.write", {"field": "Opening files", "lines": ["Open in a new tab"]})],
        "Everything is as it was.",
    )
    result = await one(at_work_in("Notepad"), model, tmp_path)
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 7, result.detail
    seen = [read.partition("[checked: ")[2].partition("]")[0] for read in model.results()]
    assert seen[3:5] == ["“Spell check” is off now", "“Spell check” is on now"]
    assert "choice “Opening files”: Open in a new window" in model.results()[5]
