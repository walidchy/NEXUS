"""What NEXUS knows about a Mac, as far as that can be tried without one. What a real one does is in `test_mac_desktop`."""

import plistlib
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from nexus.application import say as words
from nexus.domain.language.known import _ON_WINDOWS, called, everyday, program_of, programs_on
from nexus.domain.language.types import Language
from nexus.infrastructure import hardware
from nexus.infrastructure.hands import Window
from nexus.infrastructure.hosts import Application, HostError, macos
from nexus.infrastructure.hosts.macos import MacHost, described
from nexus.phone.network import Card, _router_mac
from nexus.tools.window import limits

MAC = programs_on("darwin")


# -- programs --------------------------------------------------------------------------------------


def test_every_program_of_a_mac_has_one_name_and_one_identifier() -> None:
    assert len({program.id for program in MAC}) == len(MAC)
    assert len({program.package for program in MAC}) == len(MAC)
    assert all(program.files and program.files[0] == program.files[0].casefold() for program in MAC)
    assert not any(file.endswith(".exe") for program in MAC for file in program.files)
    assert programs_on("win32") is programs_on("linux") is _ON_WINDOWS


@pytest.mark.parametrize(
    ("there", "here"),
    [("calculator", "Calculator"), ("notepad", "TextEdit"), ("settings", "System Settings"), ("explorer", "Finder")],
)
def test_what_comes_with_windows_has_its_counterpart(there: str, here: str) -> None:
    assert next(program.name for program in MAC if program.id == there) == here
    assert next((program.id for program in _ON_WINDOWS if program.id == there), None) == there


def test_a_program_that_runs_as_electron_is_known_by_its_identifier() -> None:
    assert called("com.microsoft.VSCode", "Electron", MAC) == "code"
    assert called("com.google.Chrome", "Google Chrome", MAC) == "google chrome"
    assert called("com.example.Tea", "Tea Timer", MAC) == "tea timer"
    assert called("", "Something", MAC) == "something"
    found = program_of("google chrome", "", "", MAC)
    assert found is not None and (found.id, found.role) == ("chrome", "browser")


def test_chrome_is_not_the_one_for_testing() -> None:
    """Both are Chrome by their maker, and “open Chrome” would have been answered with a question."""
    both = [
        Application("google chrome", "Google Chrome", "", "google chrome", "com.google.Chrome"),
        Application("google chrome for testing", "Google Chrome for Testing", "", "", "com.google.chrome.for.testing"),
    ]
    assert list(everyday(both, MAC)) == ["google chrome"]
    assert list(everyday(both[1:], MAC)) == ["google chrome for testing"]
    # Under a name of its own its identifier decides. And where nothing does, both have the everyday name.
    assert list(everyday([replace(both[0], id="mine", name="Mein Chrome"), both[1]], MAC)) == ["mine"]
    beta = [
        replace(both[1], id="beta", name="Google Chrome Beta"),
        replace(both[1], id="canary", name="Google Chrome Canary"),
    ]
    assert list(everyday(beta, MAC)) == ["beta", "canary"]


def app(folder: Path, name: str, **about: str) -> Path:
    place = folder / f"{name}.app" / "Contents"
    place.mkdir(parents=True)
    (place / "Info.plist").write_bytes(plistlib.dumps(about))
    return place.parent


def test_the_list_of_programs_is_that_of_the_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app(tmp_path / "Applications", "Tea Timer", CFBundleExecutable="Tea", CFBundleIdentifier="com.example.Tea")
    app(tmp_path / "Applications" / "Office", "Letters", CFBundleExecutable="Letters")
    app(tmp_path / "Applications", "Tea Timer Uninstaller")
    app(tmp_path / "System", "Tea Timer", CFBundleExecutable="Other")
    (tmp_path / "Applications" / "Broken.app").mkdir()
    monkeypatch.setattr(macos, "_FOLDERS", (tmp_path / "Applications", tmp_path / "System"))
    monkeypatch.setattr(macos, "_FINDER", tmp_path / "Finder.app")  # a real Mac has a real one
    found = {one.name: one for one in MacHost().applications()}
    assert list(found) == ["Broken", "Letters", "Tea Timer"]
    assert (found["Tea Timer"].file, found["Tea Timer"].package) == ("tea", "com.example.Tea")
    assert found["Tea Timer"].path == str(tmp_path / "Applications" / "Tea Timer.app")
    assert described(tmp_path / "Applications" / "Broken.app").file == ""


# -- the computer itself, with a pretend one -------------------------------------------------------


class Pretend(MacHost):
    """Every command goes to a list, and nothing of this computer is changed."""

    def __init__(self, *answers: "tuple[int, str]") -> None:
        self.asked: list[list[str]] = []
        self.answers = list(answers)

    async def call(self, argv: list[str], limit: float = 30) -> tuple[int, str]:
        self.asked.append(argv)
        return self.answers.pop(0) if self.answers else (0, "")


async def test_the_volume_is_read_back() -> None:
    mac = Pretend((0, "40"), (0, ""), (0, "50"))
    assert await mac.set_volume("up", 10) == 50
    assert mac.asked[1][-1] == "set volume output volume 50"
    with pytest.raises(HostError, match="has buttons of its own"):
        await Pretend((0, "missing value")).set_volume("up", 10)


async def test_the_dark_mode_is_read_back_and_can_be_taken_back() -> None:
    turned = await Pretend((0, "false"), (0, ""), (0, "true")).control("dark mode")
    assert (turned.said, turned.seen, turned.before) == ("Dark mode is on", True, ("light mode", ""))
    turned = await Pretend((0, "false"), (0, ""), (0, "false")).control("dark mode")
    assert not turned.seen


async def test_what_macos_does_not_allow_yet_says_where_it_is_allowed() -> None:
    refused = Pretend((1, "execution error: Not authorized to send Apple events to System Events. (-1743)"))
    with pytest.raises(HostError, match="Privacy & Security, Automation"):
        await refused.control("dark mode")


PORTS = """
Hardware Port: Ethernet
Device: en5
Ethernet Address: 00:00:00:00:00:00

Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 00:00:00:00:00:01
"""


async def test_the_wifi_is_that_of_the_right_card() -> None:
    mac = Pretend((0, PORTS), (0, "Wi-Fi Power (en0): On"), (0, ""), (0, "Wi-Fi Power (en0): Off"))
    turned = await mac.control("wifi off")
    assert (turned.seen, turned.before) == (True, ("wifi on", ""))
    assert mac.asked[2] == ["/usr/sbin/networksetup", "-setairportpower", "en0", "off"]
    with pytest.raises(HostError, match="no Wi-Fi"):
        await Pretend((0, "Hardware Port: Ethernet\nDevice: en5\n")).control("wifi on")


@pytest.mark.skipif(sys.platform == "darwin", reason="there it would ask the real one")
async def test_what_needs_the_libraries_of_a_mac_is_said_elsewhere() -> None:
    for action in ("lock", "brightness", "wallpaper"):
        with pytest.raises(HostError, match="only works on a Mac"):
            await Pretend().control(action, "50")


def test_the_folders_of_the_shell_are_added_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    macos._on_the_path(["/opt/homebrew/bin", "/usr/bin", ""])
    macos._on_the_path(["/opt/homebrew/bin"])
    assert macos.os.environ["PATH"] == "/usr/bin:/bin:/opt/homebrew/bin"


@pytest.mark.skipif(sys.platform == "win32", reason="there is no such shell")
def test_the_shell_is_asked_where_its_programs_are(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shell = tmp_path / "shell"
    # It greets, as many do when they start, and has a folder of its own.
    shell.write_text('#!/bin/sh\necho "Good morning"\nPATH="$PATH:/of/npm"\nshift\neval "$1"\n')
    shell.chmod(0o755)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("SHELL", str(shell))
    macos._as_the_shell_has_it()
    assert macos.os.environ["PATH"].split(":")[-1] == "/of/npm"
    monkeypatch.setenv("SHELL", str(tmp_path / "nothing"))
    macos._as_the_shell_has_it()


# -- what is out of bounds -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("program", "title", "reason"),
    [
        ("terminal", "sara — zsh", limits.COMMANDS),
        ("finder", "Papers", limits.COMMANDS),
        ("messages", "Sara", limits.MESSAGES),
        ("mail", "Inbox", limits.MESSAGES),
        ("system settings", "Privacy & Security", limits.PROTECTION),
        ("google chrome", "WhatsApp - Google Chrome", limits.MESSAGES),
        ("safari", "Mots de passe", limits.SECRETS),
        ("textedit", "letter.txt", None),
        ("system settings", "Appearance", None),
    ],
)
def test_without_full_access_these_windows_stay_closed(program: str, title: str, reason: str | None) -> None:
    window = Window(1, title, program)
    assert limits.of_window(window) == reason
    assert limits.of_window(window, full=True) == (reason if reason == limits.SECRETS else None)


@pytest.mark.parametrize("program", ["keychain access", "passwords", "securityagent"])
def test_what_keeps_the_passwords_of_a_mac_is_closed_with_every_choice(program: str) -> None:
    assert limits.of_window(Window(1, "Untitled", program), full=True) == limits.SECRETS


def test_what_weighs_is_asked_about_every_time() -> None:
    assert limits.weighs(Window(1, "sara — zsh", "terminal"))
    assert limits.weighs(Window(1, "Privacy & Security", "system settings"))
    assert not limits.weighs(Window(1, "Appearance", "system settings"))
    assert limits.starts(Window(1, "Downloads", "finder"), "Tea Timer.app")
    assert limits.starts(Window(1, "Downloads", "safari"), "Tea.dmg")
    assert not limits.starts(Window(1, "Shop", "safari"), "tea.app"), "that is the address of a site as well"


# -- the computer in words -------------------------------------------------------------------------


def test_a_mac_counts_its_cores_by_level() -> None:
    m1 = {"hw.nperflevels": 2, "hw.perflevel0.physicalcpu": 4, "hw.perflevel1.physicalcpu": 6}
    assert hardware._kinds_from_a_mac(lambda name: m1.get(name, 0).to_bytes(4, "little")) == [2] * 4 + [1] * 6
    assert hardware._kinds_from_a_mac(lambda name: b"") == [], "one with a processor by Intel has no levels"


def test_the_bin_of_a_mac_is_called_the_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(words, "_ON_A_MAC", True)
    assert words.say("files.trash", Language.ENGLISH, name="a.txt") == "Move a.txt to the trash"
    assert words.say("files.trash", Language.FRENCH, name="a.txt") == "Mettre a.txt à la corbeille"


def test_the_router_is_known_by_its_address() -> None:
    answers = {
        "/sbin/route": "   route to: default\n    gateway: 192.168.1.1\n  interface: en0\n",
        "/usr/sbin/arp": "? (192.168.1.1) at 0:1c:42:0:0:18 on en0 ifscope [ethernet]\n",
    }
    card = Card("en0", "192.168.1.20", "192.168.1.0/24")
    assert _router_mac(card, lambda *words: answers[words[0]]) == "00:1c:42:00:00:18"
    assert _router_mac(card, lambda *words: "route: writing to routing socket: not in table") is None
    answers["/usr/sbin/arp"] = "? (192.168.1.1) at (incomplete) on en0 ifscope [ethernet]\n"
    assert _router_mac(card, lambda *words: answers[words[0]]) is None
