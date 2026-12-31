"""Opening a program by the names people give it, whatever Windows calls it, wherever Windows keeps it."""

import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from nexus.bootstrap import Nexus, build
from nexus.domain.language.known import program_of
from nexus.infrastructure.hosts.base import Application, HostError
from nexus.infrastructure.hosts.windows import WindowsHost, _installed, behind
from tests.fakes import FakeHands, FakeHost

STORE = "shell:AppsFolder\\"
CALCULATOR = "Microsoft.WindowsCalculator_8wekyb3d8bbwe"
SETTINGS = "windows.immersivecontrolpanel_cw5n1h2txyewy"

ENGLISH = [
    Application("google chrome", "Google Chrome", "chrome.lnk"),
    Application("visual studio code", "Visual Studio Code", "code.lnk"),
    Application("calculator", "Calculator", f"{STORE}{CALCULATOR}!App", "", CALCULATOR),
    Application("notepad", "Notepad", "notepad.lnk", "notepad.exe"),
    Application("settings", "Settings", f"{STORE}{SETTINGS}!microsoft.windows.immersivecontrolpanel", "", SETTINGS),
]
# The same computer, set to French: Windows shows its own programs under other names.
FRENCH = [
    Application("google chrome", "Google Chrome", "chrome.lnk"),
    Application("visual studio code", "Visual Studio Code", "code.lnk"),
    Application("calculatrice", "Calculatrice", f"{STORE}{CALCULATOR}!App", "", CALCULATOR),
    Application("bloc-notes", "Bloc-notes", "notepad.lnk", "notepad.exe"),
    Application("paramètres", "Paramètres", f"{STORE}{SETTINGS}!microsoft.windows.immersivecontrolpanel", "", SETTINGS),
]


class Computer(FakeHost):
    def __init__(self, installed: list[Application]) -> None:
        super().__init__()
        self.installed = installed

    def applications(self) -> list[Application]:
        return self.installed


@pytest.fixture(params=[ENGLISH, FRENCH], ids=["Windows in English", "Windows in French"])
async def computer(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[tuple[Nexus, Computer]]:
    host = Computer(request.param)
    nexus = build(tmp_path / "data", host=host, hands=FakeHands(), applications=host.applications())
    yield nexus, host
    await nexus.operator.wait()
    nexus.database.close()


@pytest.mark.parametrize(
    ("said", "program"),
    [
        ("Open Chrome", "chrome"),
        ("Open VS Code", "code"),
        ("open vscode", "code"),
        ("Open Visual Studio Code", "code"),
        ("Open Calculator", "calculator"),
        ("open calc", "calculator"),
        ("ouvre la calculatrice", "calculator"),
        ("7ell l7asiba", "calculator"),
        ("open notepad", "notepad"),
        ("ouvre le bloc-notes", "notepad"),
        ("open settings", "settings"),
        ("ouvre les paramètres", "settings"),
    ],
)
async def test_a_program_opens_by_any_of_its_names(computer: tuple[Nexus, Computer], said: str, program: str) -> None:
    nexus, host = computer
    reply = await nexus.operator.submit(said)
    await nexus.operator.wait()
    assert reply.plan is not None, reply.message["text"]
    assert len(host.opened) == 1, (said, host.opened)
    opened = next(app for app in host.installed if app.id == host.opened[0])
    known = program_of(opened.file, opened.package, opened.name)
    assert known is not None
    assert known.id == program


async def test_what_is_really_missing_is_still_said(computer: tuple[Nexus, Computer]) -> None:
    nexus, host = computer
    reply = await nexus.operator.submit("open Photoshop")
    assert reply.plan is None
    assert reply.message["text"] == "Adobe Photoshop is not installed on this computer."
    assert host.opened == []


# -- what Windows lists ---------------------------------------------------------------------------

START_MENU = [
    ("Calculatrice", f"{CALCULATOR}!App"),
    ("Bloc-notes", "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\notepad.exe"),
    ("WhatsApp", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
    ("Google Chrome", "Chrome"),
    ("Uninstall Something", "{6D809377-6AF0-444B-8957-A3773F02200E}\\Something\\uninstall.exe"),
]


@pytest.fixture
def windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> WindowsHost:
    """A Start menu with one shortcut file, and what Windows itself lists."""
    shortcuts = tmp_path / "roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    shortcuts.mkdir(parents=True)
    (shortcuts / "Google Chrome.lnk").write_bytes(b"")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "nothing"))
    monkeypatch.setattr(WindowsHost, "_start_menu", staticmethod(lambda: START_MENU))
    return WindowsHost()


def test_store_applications_are_listed_with_what_starts_them(windows: WindowsHost) -> None:
    found = {app.id: app for app in windows.applications()}
    assert found["calculatrice"].path == f"{STORE}{CALCULATOR}!App"
    assert found["calculatrice"].package == CALCULATOR
    assert found["whatsapp"].package == "5319275A.WhatsAppDesktop_cv1g1gvanyjgm"
    assert found["bloc-notes"].file == "notepad.exe"
    # A shortcut file is opened as before, and nothing that uninstalls is offered.
    assert found["google chrome"].path.endswith("Google Chrome.lnk")
    assert not any("uninstall" in id for id in found)


def test_parts_of_windows_are_always_there_and_never_twice(windows: WindowsHost) -> None:
    found = windows.applications()
    names = [app.name for app in found]
    # In no list, and on every Windows.
    assert {"Settings", "Task Manager", "File Explorer", "Paint"} <= set(names)
    assert next(app for app in found if app.name == "Settings").path == "ms-settings:"
    # Already listed under its French name: not added a second time in English.
    assert "Calculator" not in names
    assert "Notepad" not in names
    assert len(names) == len(set(names))


def test_a_windows_that_lists_nothing_still_has_its_own_parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    monkeypatch.setattr(WindowsHost, "_start_menu", staticmethod(lambda: []))
    found = {app.name: app.path for app in WindowsHost().applications()}
    assert found["Calculator"] == "calc.exe"
    assert found["Notepad"] == "notepad.exe"


async def test_a_store_application_is_started_through_explorer(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[list[str]] = []

    async def spawn(self: WindowsHost, argv: list[str], cwd: Path | None = None) -> int:
        started.append(argv)
        return 1

    monkeypatch.setattr(WindowsHost, "spawn", spawn)
    await WindowsHost().launch(Application("calculatrice", "Calculatrice", f"{STORE}{CALCULATOR}!App", "", CALCULATOR))
    assert started == [["explorer.exe", f"{STORE}{CALCULATOR}!App"]]


@pytest.mark.skipif(sys.platform != "win32", reason="This asks the real Windows")
def test_this_windows_gives_its_start_menu() -> None:
    listed = WindowsHost._start_menu()
    assert listed, "Windows listed nothing"
    assert all(name and start for name, start in listed)
    found = WindowsHost().applications()
    known = {program.id for app in found if (program := program_of(app.file, app.package, app.name))}
    assert {"settings", "task-manager", "explorer", "notepad", "calculator"} <= known


async def test_a_program_installed_a_moment_ago_is_found(tmp_path: Path) -> None:
    """The list is read again before NEXUS says that something is missing."""
    host = Computer([Application("google chrome", "Google Chrome", "chrome.lnk")])
    nexus = build(tmp_path / "data", host=host, hands=FakeHands(), applications=host.applications())
    host.installed = [*host.installed, Application("visual studio code", "Visual Studio Code", "code.lnk")]
    reply = await nexus.operator.submit("open vs code")
    await nexus.operator.wait()
    assert reply.plan is not None, reply.message["text"]
    assert host.opened == ["visual studio code"]
    # What is still missing is said at once, without reading the list every time.
    reply = await nexus.operator.submit("open Photoshop")
    assert reply.message["text"] == "Adobe Photoshop is not installed on this computer."
    nexus.database.close()


async def test_another_program_with_nearly_that_name_is_not_what_was_meant(tmp_path: Path) -> None:
    """Found on a Mac without VS Code: “Did you mean “open Xcode”?”"""
    host = Computer([Application("xcode", "Xcode", "xcode.lnk")])
    nexus = build(tmp_path / "data", host=host, hands=FakeHands(), applications=host.applications())
    reply = await nexus.operator.submit("open VS Code")
    assert reply.message["text"] == "Visual Studio Code is not installed on this computer."
    assert "suggestion" not in reply.message["data"]
    nexus.database.close()


async def test_the_window_can_list_what_can_be_opened(tmp_path: Path) -> None:
    import httpx

    from nexus.api.app import create_app

    host = Computer(FRENCH)
    nexus = build(tmp_path / "data", host=host, hands=FakeHands(), applications=host.applications())
    transport = httpx.ASGITransport(create_app(nexus, "t" * 43))
    headers = {"authorization": "Bearer " + "t" * 43}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=headers) as client:
        found = (await client.get("/api/machine/applications")).json()
    assert {"id": "calculatrice", "name": "Calculatrice", "program": "calculator"} in found
    assert {"id": "paramètres", "name": "Paramètres", "program": "settings"} in found
    nexus.database.close()


# -- the program behind a name ----------------------------------------------------------------------


def shortcut(target: str, wide: bool = False) -> bytes:
    """The parts of a Windows shortcut that say where it leads, laid out as Microsoft describes them ([MS-SHLLINK])."""
    head = 0x24 if wide else 0x1C
    volume, plain = bytes(16), target.encode("cp1252", "replace") + b"\0"
    at = head + len(volume)
    named = [head, 1, head, at, 0, at + len(plain) - 1]
    if wide:
        named += [at + len(plain), at + len(plain)]
    body = b"".join(number.to_bytes(4, "little") for number in named) + volume + plain
    body += (target + "\0").encode("utf-16-le") if wide else b""
    info = (len(body) + 4).to_bytes(4, "little") + body
    items = b"\x02\x00\x00\x00"  # a list of places, which is skipped by its length
    header = b"\x4c\0\0\0" + bytes(16) + (0b11).to_bytes(4, "little") + bytes(52)
    return header + len(items).to_bytes(2, "little") + items + info


@pytest.mark.parametrize("wide", [False, True])
def test_a_shortcut_says_which_program_it_starts(tmp_path: Path, wide: bool) -> None:
    program = tmp_path / ("Éditeur.exe" if wide else "Editor.exe")
    program.write_bytes(b"MZ")
    link = tmp_path / "Editor.lnk"
    link.write_bytes(shortcut(str(program), wide))
    assert behind(link) == str(program)
    program.unlink()
    assert behind(link) is None, "a program that is gone is not started"


@pytest.mark.parametrize("content", [b"", b"\x4c\0\0\0", bytes(200), shortcut("x")[:90]])
def test_a_broken_shortcut_leads_nowhere(tmp_path: Path, content: bytes) -> None:
    link = tmp_path / "Broken.lnk"
    link.write_bytes(content)
    assert behind(link) is None and behind(tmp_path / "gone.lnk") is None and behind(tmp_path / "x.exe") is None


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folders in which Windows keeps programs, and nothing in the path."""
    for name, place in (("LOCALAPPDATA", "local"), ("ProgramFiles", "all"), ("ProgramFiles(x86)", "old")):
        (tmp_path / place).mkdir()
        monkeypatch.setenv(name, str(tmp_path / place))
    monkeypatch.setattr("nexus.infrastructure.hosts.windows._told_to_windows", lambda file: None)
    monkeypatch.setattr("nexus.infrastructure.hosts.windows.shutil.which", lambda name: None)
    return tmp_path


def test_an_editor_is_found_although_its_command_is_not_in_the_path(
    folders: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The box “Add to PATH” was not ticked, or NEXUS started with Windows and sees an older path."""
    looks: list[int] = []
    monkeypatch.setattr("nexus.infrastructure.hosts.windows._installed", lambda: looks.append(1) or _installed())
    host = WindowsHost()
    assert host.editor() is None and host.editor("cursor") is None
    assert len(looks) == 1, "one look through these folders answers for every editor"
    monkeypatch.setattr("nexus.infrastructure.hosts.windows._LOOKS_AGAIN", 0)
    code = folders / "local" / "Programs" / "Microsoft VS Code" / "code.exe"
    code.parent.mkdir(parents=True)
    code.write_bytes(b"MZ")
    assert host.editor() == (str(code), "VS Code") and host.editor("code") == host.editor("VS Code") == host.editor()
    assert host.editor("cursor") is None
    code.unlink()
    assert host.editor() is None, "an editor that was removed is not remembered"


async def test_a_browser_is_started_with_the_page_and_not_through_its_shortcut(
    folders: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []

    async def spawn(self: WindowsHost, argv: list[str], cwd: Path | None = None) -> int:
        started.append(argv)
        return 1

    monkeypatch.setattr(WindowsHost, "spawn", spawn)
    chrome = folders / "all" / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_bytes(b"MZ")
    page = 'https://example.org/a?b=1" --flag'
    await WindowsHost().open_address(page, Application("google chrome", "Google Chrome", "C:\\x\\Google Chrome.lnk"))
    assert started == [[str(chrome), page]], "one argument, whatever stands in it"
    # One that NEXUS has no name for is found through its shortcut.
    other = folders / "Surf.exe"
    other.write_bytes(b"MZ")
    link = folders / "Surf.lnk"
    link.write_bytes(shortcut(str(other)))
    await WindowsHost().start_with(Application("surf", "Surf", str(link)), "https://example.org/")
    assert started[-1] == [str(other), "https://example.org/"]
    with pytest.raises(HostError, match="Edge was not found"):
        await WindowsHost().start_with(Application("microsoft edge", "Microsoft Edge", "x.lnk"), "https://example.org/")
    with pytest.raises(HostError, match="Only web addresses"):
        await WindowsHost().open_address("file:///c:/x", Application("google chrome", "Google Chrome", "x.lnk"))
