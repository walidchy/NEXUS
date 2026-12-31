"""What only a Mac has: sheets that hang in a window, panels for files, menus at the top of the screen, and a system that
puts right what is typed.

It moves the real mouse and keyboard, so it runs only where that is expected.
"""

import contextlib
import plistlib
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from evals.real import ended_afterwards
from nexus.bootstrap import Nexus
from nexus.infrastructure.hands import Control, Hands, Window, current_hands
from nexus.infrastructure.hands.base import CLICKABLE, find_control
from nexus.infrastructure.hosts.macos import MacHost
from nexus.infrastructure.machine import Machine
from nexus.security import keychain
from nexus.security.secrets import OnAMac
from nexus.tools.window import view
from tests.desktop.help import CHROME, browsing, on_a_mac, showing

pytestmark = on_a_mac
OF_THE_USER = str(Path.home())  # as it is now: a test has a home of its own
# As it is written by whoever writes in Darija with Latin letters. macOS made “China” of the first word on the second line.
WORDS = "wach labas 3lik, teh adn i dont kno. milk\nchno derti lyoum, é à ç خبز"


@pytest.fixture
def hands() -> Hands:
    return current_hands()


def window_of(hands: Hands, app: str, title: str = "", patience: float = 20) -> Window:
    until = time.monotonic() + patience
    while time.monotonic() < until:
        found = [window for window in hands.windows() if window.app == app and window.title.startswith(title)]
        if found:
            return found[0]
        time.sleep(0.2)
    raise AssertionError(f"{app} has no window “{title}”: {[(one.app, one.title) for one in hands.windows()]}")


def page_of(hands: Hands, window: Window) -> Control:
    return next(control for control in hands.look(window.id) if control.long)


@contextlib.contextmanager
def editing(hands: Hands, file: Path, text: str = "") -> Iterator[Window]:
    file.write_text(text, encoding="utf-8")
    with ended_afterwards("textedit"):
        subprocess.run(["/usr/bin/open", "-a", "TextEdit", str(file)], check=True, timeout=30)
        window = window_of(hands, "textedit", file.stem)
        time.sleep(1)
        yield window


def test_what_is_typed_arrives_as_it_was_given(hands: Hands, tmp_path: Path) -> None:
    with editing(hands, tmp_path / "letter.txt", "Dear Sara,\n") as window:
        hands.fill(window.id, WORDS, page_of(hands, window), after=True)
        assert page_of(hands, window).value == f"Dear Sara,\n{WORDS}"
        hands.keys(window.id, "ctrl+s")
        time.sleep(1)
        assert (tmp_path / "letter.txt").read_text(encoding="utf-8") == f"Dear Sara,\n{WORDS}"
        # It is one step for the user who wants it back.
        hands.keys(window.id, "ctrl+z")
        time.sleep(0.5)
        assert page_of(hands, window).value == "Dear Sara,\n"


def test_a_sheet_is_a_dialog_with_a_number_of_its_own(hands: Hands, tmp_path: Path) -> None:
    with editing(hands, tmp_path / "plan.txt", "one") as window:
        hands.keys(window.id, "ctrl+shift+s")  # Duplicate, whose copy asks for a name when it is saved
        time.sleep(1.5)
        copy = window_of(hands, "textedit")
        assert copy.id != window.id
        hands.keys(copy.id, "ctrl+s")
        time.sleep(1.5)
        sheet = hands.active(copy.id)
        assert sheet.id != copy.id and sheet.id not in {one.id for one in hands.windows()}
        seen = hands.look(sheet.id)
        assert view.saves(seen)
        field = next(control for control in seen if control.key in view.FILE_FIELD)
        hands.fill(sheet.id, str(tmp_path / "copy of it.txt"), field)
        hands.press(sheet.id, next(control for control in hands.look(sheet.id) if control.key in view.GO_ON))
        time.sleep(1.5)
        assert (tmp_path / "copy of it.txt").read_text(encoding="utf-8") == "one"
        assert hands.active(copy.id).id == copy.id


def test_a_file_is_opened_in_the_panel_for_it(hands: Hands, tmp_path: Path) -> None:
    (tmp_path / "other.txt").write_text("other", encoding="utf-8")
    with editing(hands, tmp_path / "first.txt", "first") as window:
        hands.keys(window.id, "ctrl+o")
        time.sleep(2)
        panel = hands.active(window.id)
        seen = hands.look(panel.id)
        assert view.for_a_file(seen) and not view.saves(seen), [(one.role, one.name, one.key) for one in seen]
        # A folder that is not there leaves no question open behind it.
        field = next(control for control in seen if control.key in view.FILE_FIELD)
        with pytest.raises(Exception, match="did not take the name"):
            hands.fill(panel.id, str(tmp_path / "nowhere" / "x.txt"), field)
        time.sleep(0.5)
        field = next(control for control in hands.look(panel.id) if control.key in view.FILE_FIELD)
        hands.fill(panel.id, str(tmp_path / "other.txt"), field)
        hands.press(panel.id, next(control for control in hands.look(panel.id) if control.key in view.GO_ON))
        assert page_of(hands, window_of(hands, "textedit", "other")).value == "other"


def test_the_menus_at_the_top_are_those_of_the_program(hands: Hands, tmp_path: Path) -> None:
    with editing(hands, tmp_path / "menu.txt", "words") as window:
        menus = [control.name for control in hands.look(window.id) if control.role == "menuitem"]
        assert menus[:4] == ["TextEdit", "File", "Edit", "Format"]
        hands.press(window.id, find_control(hands.look(window.id), "Format", frozenset({"menuitem"})))
        time.sleep(0.5)
        opened = {control.name for control in hands.look(window.id) if control.role == "menuitem"}
        hands.keys(window.id, "esc")
        assert "Make Rich Text" in opened


def test_a_file_is_chosen_and_opened_in_the_finder(hands: Hands, tmp_path: Path) -> None:
    folder = tmp_path / "Papers of a test"
    folder.mkdir()
    (folder / "tea.txt").write_text("tea", encoding="utf-8")
    subprocess.run(["/usr/bin/open", str(folder)], check=True, timeout=30)
    window = window_of(hands, "finder", folder.name)
    time.sleep(1)
    with ended_afterwards("textedit"):
        hands.press(window.id, find_control(hands.look(window.id), "tea.txt", CLICKABLE))
        time.sleep(0.5)
        tea = find_control(hands.look(window.id), "tea.txt", CLICKABLE)
        assert tea.state == "chosen"
        hands.point(window.id, "double", tea.center)
        assert window_of(hands, "textedit", "tea")
    hands.close(window.id)


@pytest.mark.parametrize("anew", [False, True], ids=["as-it-was", "drawn-anew"])
def test_a_page_of_the_settings_that_is_further_down_is_opened(hands: Hands, anew: bool) -> None:
    """The list of the settings is drawn anew now and then, and the row that was found before is gone."""
    with ended_afterwards("system settings"):
        subprocess.run(["/usr/bin/open", "-a", "System Settings"], check=True, timeout=30)
        window, until = window_of(hands, "system settings"), time.monotonic() + 40
        # The first time its list comes a good while after the window.
        while not (rows := [one for one in hands.look(window.id) if one.name == "Privacy & Security"]):
            assert time.monotonic() < until, "the list of the settings did not come"
            time.sleep(0.5)
        row = find_control(rows, "Privacy & Security", frozenset({"treeitem"}))
        assert row.beyond
        if anew:
            from ApplicationServices import AXUIElementCreateApplication

            elements = hands._elements  # type: ignore[attr-defined]
            elements[row.id] = AXUIElementCreateApplication(2**22)  # of a program that is not there
        hands.press(window.id, row)
        time.sleep(2)
        assert hands.active(window.id).title == "Privacy & Security"


def test_a_picture_of_a_window_is_taken_while_another_one_lies_over_it(
    program: list[str], form: Path, desk: Nexus
) -> None:
    """What is read from the screen is the window that is meant, and not the one before it."""
    hands = desk.box.hands
    window = hands.target("Registration")
    with showing(program, form, "preferences"):
        over = hands.target("Paper")
        hands.show(over.id, "maximise")
        time.sleep(0.5)
        assert hands.target().id == over.id
        drawn = hands.picture(window.id)
        assert drawn is not None
        buttons = [one for one in hands.controls(window.id) if one.role == "button" and one.name in {"Keep", "Send"}]
        assert {desk.box.vision.words_at(drawn, one.center) for one in buttons} == {"Keep", "Send"}


async def test_the_programs_of_this_mac_are_found_and_the_sound_is_set() -> None:
    host = MacHost()
    found = {app.name: app for app in host.applications()}
    assert {"Calculator", "Finder", "Safari", "System Settings", "TextEdit"} <= set(found)
    about = plistlib.loads((Path(found["Safari"].path) / "Contents" / "Info.plist").read_bytes())
    assert found["Safari"].package == about["CFBundleIdentifier"]
    assert await host.set_volume("set", 40) == 40
    assert await host.set_volume("up", 10) == 50


def test_what_uses_the_memory_is_called_as_people_call_it(tmp_path: Path) -> None:
    """A page of a browser is a process of its own, with a name that nobody knows."""
    (page := tmp_path / "page.html").write_text("<title>cats</title><h1>cats</h1>", encoding="utf-8")
    machine, until = Machine(), time.monotonic() + 40
    with ended_afterwards("safari"), browsing(CHROME, tmp_path, "cats"):
        subprocess.run(["/usr/bin/open", "-a", "Safari", str(page)], check=True, timeout=30)
        while time.monotonic() < until:
            rows = {row.name: row.count for row in machine.processes(1000, "memory")}
            if rows.get("Safari", 0) > 1 and rows.get("Google Chrome", 0) > 1:
                break
            time.sleep(0.5)
        assert rows.get("Safari", 0) > 1 and rows.get("Google Chrome", 0) > 1, rows
        assert not [name for name in rows if " Helper" in name], rows


def test_a_mac_without_a_keychain_is_a_no_and_not_a_question() -> None:
    """The home of a test has none. macOS asked “Keychain Not Found” about it, and whoever saved a key waited for the answer."""
    began = time.monotonic()
    chain = keychain.MacKeychain()
    assert (chain.entries(), chain.write({"claude_key": "sk-one"})) == ([], False)
    assert time.monotonic() - began < 2


def test_keys_lie_in_one_entry_of_the_real_keychain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Under a name of its own, so that nothing of a user is touched. macOS looks for the keychain in the home of the user."""
    monkeypatch.setenv("HOME", OF_THE_USER)
    monkeypatch.setattr(keychain, "SERVICE", "NEXUS on trial")
    chain = keychain.MacKeychain()
    try:
        store = OnAMac(chain)
        assert not store.has("claude_key")
        assert store.set("claude_key", "sk-one")
        assert store.set("mail sara@example.com", "wörd خبز")
        [entry] = chain.entries()
        assert entry.names == {"claude_key", "mail sara@example.com"}
        again = OnAMac(chain)
        assert (again.get("claude_key"), again.get("mail sara@example.com")) == ("sk-one", "wörd خبز")
        again.remove("claude_key")
        assert not OnAMac(chain).has("claude_key")
        # macOS names the programs that may read it. This is what somebody finds who looks for it there.
        seen = ["/usr/bin/security", "find-generic-password", "-s", "NEXUS on trial"]
        assert "sara@example.com" in subprocess.run(seen, capture_output=True, text=True, check=True).stdout
    finally:
        for entry in chain.entries():
            chain.remove(entry)
    assert chain.entries() == []
