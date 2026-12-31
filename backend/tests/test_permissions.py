"""What macOS asks before a program may hear, work in other programs or see their windows. The macOS here is a pretend one, and
puts no question to anybody."""

import sys
from types import SimpleNamespace

import pytest

from nexus.infrastructure import permissions


class PretendMac:
    """The three answers, and what was asked for."""

    def __init__(self) -> None:
        self.version = (15, 8)
        self.hears, self.trusted, self.sees_at_the_start, self.pictures = 0, False, False, False
        self.answering: set[int] = set()
        self.asked: list[str] = []
        self.ran: list[tuple[str, ...]] = []
        self.taken = 0

    def picture(self, window: int | None = None) -> bytes | None:
        self.taken += 1
        return b"a picture" if self.pictures else None


DOCK, NOTES, MAIL = 11, 22, 33


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> PretendMac:
    mac = PretendMac()
    dock = SimpleNamespace(processIdentifier=lambda: DOCK)
    device = SimpleNamespace(
        authorizationStatusForMediaType_=lambda kind: mac.hears,
        requestAccessForMediaType_completionHandler_=lambda kind, done: mac.asked.append("microphone"),
    )
    trust = SimpleNamespace(
        AXIsProcessTrusted=lambda: mac.trusted,
        AXIsProcessTrustedWithOptions=lambda options: mac.asked.append("accessibility"),
        AXUIElementCreateApplication=lambda process: process,
        AXUIElementCopyAttributeValue=lambda process, name, _: (0 if process in mac.answering else -25211, None),
    )
    running = SimpleNamespace(runningApplicationsWithBundleIdentifier_=lambda name: [dock])
    quartz = SimpleNamespace(
        CGPreflightScreenCaptureAccess=lambda: mac.sees_at_the_start,
        CGRequestScreenCaptureAccess=lambda: mac.asked.append("screen"),
        CGWindowListCopyWindowInfo=lambda which, of: [
            {"kCGWindowNumber": number, "kCGWindowLayer": 0, "kCGWindowOwnerName": name, "kCGWindowOwnerPID": process}
            for number, name, process in ((4, "NEXUS", 1), (7, "Notes", NOTES), (8, "Mail", MAIL))
        ],
        kCGWindowListOptionOnScreenOnly=1,
        kCGWindowListExcludeDesktopElements=16,
        kCGNullWindowID=0,
    )
    monkeypatch.setitem(sys.modules, "AVFoundation", SimpleNamespace(AVCaptureDevice=device, AVMediaTypeAudio="soun"))
    monkeypatch.setitem(sys.modules, "AppKit", SimpleNamespace(NSRunningApplication=running))
    monkeypatch.setitem(sys.modules, "ApplicationServices", trust)
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    monkeypatch.setattr(permissions, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(permissions, "_run", lambda *words: mac.ran.append(words))
    monkeypatch.setattr(permissions, "picture", mac.picture)
    monkeypatch.setattr(permissions, "_version", lambda: mac.version)
    monkeypatch.setattr(permissions, "_ASKED", set())
    monkeypatch.setattr(permissions, "_REMINDED", {})
    return mac


def given() -> list[str]:
    return [one.id for one in permissions.permissions() if one.given]


def test_nothing_is_asked_for_by_looking_what_was_given(mac: PretendMac) -> None:
    assert [one.id for one in permissions.permissions()] == ["microphone", "accessibility", "screen"]
    assert not given()
    # A picture would put the question of macOS by itself.
    assert not mac.asked and not mac.ran and not mac.taken
    mac.hears, mac.trusted, mac.sees_at_the_start = 3, True, True
    assert given() == ["microphone", "accessibility", "screen"]


def test_a_yes_for_the_screen_is_seen_without_a_new_start(mac: PretendMac) -> None:
    """macOS tells a program only at its start. The one that takes pictures starts each time."""
    permissions.ask("screen")
    assert mac.asked == ["screen"]
    assert not given()
    mac.pictures = True
    assert given() == ["screen"]


@pytest.mark.parametrize("version", [(26, 7), (27, 0), (27, 3)])
def test_a_yes_for_other_programs_is_seen_without_a_new_start(mac: PretendMac, version: tuple[int, int]) -> None:
    """From macOS 26 on the word of the system stays a no in a program that runs, and its questions are answered."""
    mac.version = version
    assert not given()
    mac.answering = {DOCK, NOTES, MAIL}
    assert given() == ["accessibility"]
    assert permissions.works_in_others(NOTES)
    # A yes that is taken back is one no more.
    mac.answering = set()
    assert not given() and not permissions.works_in_others(NOTES)


def test_a_yes_for_a_few_programs_is_one_for_these_only(mac: PretendMac) -> None:
    """From 27.3 on macOS says yes in general as soon as one program is allowed."""
    mac.version, mac.trusted, mac.answering = (27, 3), True, {NOTES}
    assert permissions.works_in_others(NOTES) and not permissions.works_in_others(MAIL)
    others = permissions.permissions()[1]
    assert (others.given, others.some) == (False, True)
    # What was chosen stays, whatever is asked for later.
    permissions.ask("accessibility")
    assert [words[0] for words in mac.ran] == ["/usr/bin/open"]


def test_where_macos_puts_no_question_its_list_is_opened(mac: PretendMac) -> None:
    mac.version = (27, 3)
    assert [one.by_hand for one in permissions.permissions()] == [False, True, False]
    permissions.ask("accessibility")
    assert not mac.asked
    reset, opened = mac.ran
    assert reset[1:3] == ("reset", "Accessibility"), "what was allowed the version before counts for nothing"
    assert opened[0] == "/usr/bin/open" and opened[1].endswith("Privacy_Accessibility")


@pytest.mark.parametrize(
    ("version", "others", "screen"),
    [
        ((14, 8), "Accessibility", "Screen Recording"),
        ((26, 7), "Accessibility", "Screen & System Audio Recording"),
        ((27, 0), "Device Control and Data Access", "Screen & System Audio Recording"),
        ((27, 3), "System & App Protection Override", "Screen & System Audio Recording"),
        ((28, 0), "System & App Protection Override", "Screen & System Audio Recording"),
    ],
)
def test_it_is_called_as_this_macos_calls_it(
    mac: PretendMac, version: tuple[int, int], others: str, screen: str
) -> None:
    mac.version = version
    assert [one.called for one in permissions.permissions()] == ["Microphone", others, screen]
    assert permissions.refused("accessibility").endswith(f"Allow it in System Settings, Privacy & Security, {others}.")


@pytest.mark.parametrize(("told", "version"), [("27.3.1", (27, 3)), ("26.7", (26, 7)), ("15", (15, 0)), ("", (0, 0))])
def test_the_version_of_macos_is_read(told: str, version: tuple[int, int], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.mac_ver", lambda: (told, ("", "", ""), ""))
    permissions._version.cache_clear()
    assert permissions._version() == version
    permissions._version.cache_clear()


def test_an_answer_of_the_version_before_is_taken_back_before_macos_asks_again(mac: PretendMac) -> None:
    permissions.ask("accessibility")
    permissions.ask("screen")
    assert mac.ran == [
        ("/usr/bin/tccutil", "reset", "Accessibility", "com.walidchyboub.nexus"),
        ("/usr/bin/tccutil", "reset", "ScreenCapture", "com.walidchyboub.nexus"),
    ]
    assert mac.asked == ["accessibility", "screen"]
    # What was given is left alone.
    mac.trusted, mac.sees_at_the_start = True, True
    permissions.ask("accessibility")
    permissions.ask("screen")
    assert len(mac.ran) == len(mac.asked) == 2


def test_after_a_no_for_the_microphone_its_page_opens(mac: PretendMac) -> None:
    permissions.ask("microphone")
    assert mac.asked == ["microphone"]
    mac.hears = 2
    permissions.ask("microphone")
    assert mac.asked == ["microphone"]
    assert mac.ran[-1][1].endswith("Privacy_Microphone")


def test_whoever_listens_is_told_why_it_is_silent_and_is_reminded_once(mac: PretendMac) -> None:
    assert "Choose Allow" in permissions.may_hear()
    assert "Choose Allow" in permissions.may_hear()
    assert mac.asked == ["microphone"]
    mac.hears = 2
    assert permissions.may_hear() == permissions.refused("microphone")
    mac.hears = 3
    assert permissions.may_hear() == ""
