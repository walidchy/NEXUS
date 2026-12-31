"""What macOS asks its user before a program may do it: to hear, to work in other programs, and to see their windows.

Everything here is about a Mac, and says elsewhere that there is nothing to ask. macOS keeps an answer for a program as it
was signed. NEXUS is signed anew with every version, and by nobody whom macOS knows. So after an update the old answer is
still in the list, and counts for nothing. Asked from here, such an answer is taken back first, and macOS puts its question
again.

For the right to work in other programs macOS puts no question from 27.3 on. Its user adds a program to a list there, and
allows it all others or only a few of them.
"""

import contextlib
import functools
import logging
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

log = logging.getLogger(__name__)

Id = Literal["microphone", "accessibility", "screen"]
_APPLICATION = "com.walidchyboub.nexus"
_NOT_ASKED_YET, _YES = 0, 3
# What was asked for since the start.
_ASKED: set[Id] = set()
_PAGE = "x-apple.systempreferences:com.apple.preference.security?Privacy_"
# What the accessibility layer says to a question: it was answered, or NEXUS may not ask.
_ANSWERED, _REFUSED = 0, -25211


class Permission(BaseModel):
    id: Id
    given: bool
    # The word that this macOS has for it in its settings.
    called: str
    # Not everywhere, but in a few programs that the user has chosen.
    some: bool = False
    # macOS puts no question: NEXUS is added to the list there by its user.
    by_hand: bool = False


def permissions() -> list[Permission]:
    """What has been answered so far. Where nobody asks, there is nothing."""
    if sys.platform != "darwin":
        return []
    everywhere = works_in_others()
    return [
        Permission(id="microphone", given=hears() == _YES, called=called("microphone")),
        Permission(
            id="accessibility",
            given=everywhere,
            called=called("accessibility"),
            some=not everywhere and _works_in_some(),
            by_hand=_by_hand(),
        ),
        Permission(id="screen", given=sees(), called=called("screen")),
    ]


def called(id: Id) -> str:
    """The word that this macOS has for it in its settings. For one of them it had three so far."""
    if id == "microphone":
        return "Microphone"
    if id == "screen":
        return "Screen & System Audio Recording" if _version() >= (15, 0) else "Screen Recording"
    if _by_hand():
        return "System & App Protection Override"
    return "Device Control and Data Access" if _version() >= (27, 0) else "Accessibility"


def refused(id: Id) -> str:
    """What is said when macOS does not let NEXUS do it."""
    what = {
        "microphone": "use the microphone",
        "accessibility": "work in this program yet",
        "screen": "see windows yet",
    }
    return f"macOS does not let NEXUS {what[id]}. Allow it in System Settings, Privacy & Security, {called(id)}."


@functools.cache
def _version() -> tuple[int, int]:
    """Of macOS: 27.3.1 is (27, 3)."""
    major, _, rest = platform.mac_ver()[0].partition(".")
    return int(major or 0), int(rest.partition(".")[0] or 0)


def _by_hand() -> bool:
    return _version() >= (27, 3)


def hears() -> int:
    """The answer for the microphone, as the number macOS has for it."""
    if sys.platform != "darwin":
        return _YES
    try:
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
    except ImportError:  # a checkout without that part. Then macOS says it to whoever listens
        return _YES
    return int(AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio))


def may_hear() -> str:
    """Why nothing can be heard, or nothing. Without a yes the microphone opens all the same, and gives only silence."""
    state = hears()
    if state == _NOT_ASKED_YET:
        remind("microphone")
        return "macOS asks whether NEXUS may use the microphone. Choose Allow, and it hears you."
    return "" if state == _YES else refused("microphone")


def works_in_others(process: int = 0) -> bool:
    """Whether NEXUS may work in every other program, or in this one."""
    if sys.platform != "darwin":
        return True
    from ApplicationServices import AXIsProcessTrusted

    told = bool(AXIsProcessTrusted())
    if told and not _by_hand():
        return True
    # This is not to be relied on. From macOS 26 on it goes on saying no in a program that runs already, whose questions are
    # answered since the yes. And from 27.3 on it says yes as soon as a single program is allowed. So a question is put: to
    # the Dock, which is always there and which nobody chooses, or to the program that is meant.
    said = _asked(process if process and _by_hand() else _dock())
    return said == _ANSWERED if said in (_ANSWERED, _REFUSED) else told


def _works_in_some() -> bool:
    return _by_hand() and any(
        _asked(process) == _ANSWERED for process in {one["kCGWindowOwnerPID"] for one in _others()}
    )


def _asked(process: int) -> int:
    """What the accessibility layer says when this program is asked what it is."""
    from ApplicationServices import AXUIElementCopyAttributeValue, AXUIElementCreateApplication

    return int(AXUIElementCopyAttributeValue(AXUIElementCreateApplication(process), "AXRole", None)[0])


def _dock() -> int:
    from AppKit import NSRunningApplication

    there = NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.apple.dock")
    return int(there[0].processIdentifier()) if there else 0


def _others() -> list[Any]:
    """The windows of other programs that are on the screen."""
    import Quartz

    shown = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    return [
        one
        for one in Quartz.CGWindowListCopyWindowInfo(shown, Quartz.kCGNullWindowID) or ()
        if not one["kCGWindowLayer"] and one["kCGWindowOwnerName"] != "NEXUS"
    ]


def sees() -> bool:
    if sys.platform != "darwin":
        return True
    import Quartz

    if Quartz.CGPreflightScreenCaptureAccess():
        return True
    if "screen" not in _ASKED:
        return False
    # A program learns of a yes only when it starts anew. The one of macOS that takes pictures starts each time, and it
    # is let or not in the name of NEXUS: so it is asked for the window of somebody else. It would put the question of
    # macOS itself, and is left alone until somebody wanted that.
    others = _others()
    return bool(others) and picture(others[0]["kCGWindowNumber"]) is not None


def picture(window: int | None = None) -> bytes | None:
    """One window, without what lies over it, or the whole first screen, as macOS itself draws it. It lies on the disk for a
    moment, in a folder that nobody else can read."""
    with tempfile.TemporaryDirectory(prefix="nexus-look-") as folder:
        file = Path(folder) / "picture.png"
        what = ["-m"] if window is None else ["-o", f"-l{window}"]
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(
                ["/usr/sbin/screencapture", "-x", *what, str(file)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=10,
                check=False,
            )
            return file.read_bytes()
    return None


_REMINDED: dict[Id, float] = {}


def remind(id: Id) -> None:
    """The same from the middle of the work, where one refusal follows another: once in a minute at most."""
    if time.monotonic() - _REMINDED.get(id, float("-inf")) > 60:
        _REMINDED[id] = time.monotonic()
        ask(id)


def ask(id: Id) -> None:
    """Let macOS put its question. Where it was answered with no, the page opens on which that can be changed."""
    if sys.platform != "darwin":
        return
    _ASKED.add(id)
    if id == "microphone":
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio

        if hears() == _NOT_ASKED_YET:
            AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, lambda granted: None)
        else:
            _run("/usr/bin/open", f"{_PAGE}Microphone")
        return
    if id == "accessibility" and not works_in_others():
        from ApplicationServices import AXIsProcessTrustedWithOptions

        if not _works_in_some():  # what the user has chosen stays
            _run("/usr/bin/tccutil", "reset", "Accessibility", _APPLICATION)
        if _by_hand():
            _run("/usr/bin/open", f"{_PAGE}Accessibility")
        else:
            AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True})
    if id == "screen" and not sees():
        import Quartz

        _run("/usr/bin/tccutil", "reset", "ScreenCapture", _APPLICATION)
        Quartz.CGRequestScreenCaptureAccess()


def _run(*words: str) -> None:
    try:
        subprocess.run(words, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        log.info("%s did not run: %s", words[0], error)
