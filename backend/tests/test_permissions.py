"""What macOS asks before a program may hear, work in other programs or see their windows. The macOS here is a pretend one, and
puts no question to anybody."""

import sys
from types import SimpleNamespace

import pytest

from nexus.infrastructure import permissions


class PretendMac:
    """The three answers, and what was asked for."""

    def __init__(self) -> None:
        self.hears, self.trusted, self.sees_at_the_start, self.pictures = 0, False, False, False
        self.asked: list[str] = []
        self.ran: list[tuple[str, ...]] = []
        self.taken = 0

    def picture(self, window: int | None = None) -> bytes | None:
        self.taken += 1
        return b"a picture" if self.pictures else None


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> PretendMac:
    mac = PretendMac()
    device = SimpleNamespace(
        authorizationStatusForMediaType_=lambda kind: mac.hears,
        requestAccessForMediaType_completionHandler_=lambda kind, done: mac.asked.append("microphone"),
    )
    trust = SimpleNamespace(
        AXIsProcessTrusted=lambda: mac.trusted,
        AXIsProcessTrustedWithOptions=lambda options: mac.asked.append("accessibility"),
    )
    quartz = SimpleNamespace(
        CGPreflightScreenCaptureAccess=lambda: mac.sees_at_the_start,
        CGRequestScreenCaptureAccess=lambda: mac.asked.append("screen"),
        CGWindowListCopyWindowInfo=lambda which, of: [
            {"kCGWindowNumber": 4, "kCGWindowLayer": 0, "kCGWindowOwnerName": "NEXUS"},
            {"kCGWindowNumber": 7, "kCGWindowLayer": 0, "kCGWindowOwnerName": "Notes"},
        ],
        kCGWindowListOptionOnScreenOnly=1,
        kCGWindowListExcludeDesktopElements=16,
        kCGNullWindowID=0,
    )
    monkeypatch.setitem(sys.modules, "AVFoundation", SimpleNamespace(AVCaptureDevice=device, AVMediaTypeAudio="soun"))
    monkeypatch.setitem(sys.modules, "ApplicationServices", trust)
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    monkeypatch.setattr(permissions, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(permissions, "_run", lambda *words: mac.ran.append(words))
    monkeypatch.setattr(permissions, "picture", mac.picture)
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
    assert permissions.may_hear() == permissions.MICROPHONE
    mac.hears = 3
    assert permissions.may_hear() == ""
