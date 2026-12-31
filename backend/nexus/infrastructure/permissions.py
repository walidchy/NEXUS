"""What macOS asks its user before a program may do it: to hear, to work in other programs, and to see their windows.

Everything here is about a Mac, and says elsewhere that there is nothing to ask. macOS keeps an answer for a program as it
was signed. NEXUS is signed anew with every version, and by nobody whom macOS knows. So after an update the old answer is
still in the list, and counts for nothing. Asked from here, such an answer is taken back first, and macOS puts its question
again.
"""

import contextlib
import logging
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

log = logging.getLogger(__name__)

Id = Literal["microphone", "accessibility", "screen"]
_APPLICATION = "com.walidchyboub.nexus"
_NOT_ASKED_YET, _YES = 0, 3
# What was asked for since the start.
_ASKED: set[Id] = set()
_PAGE = "x-apple.systempreferences:com.apple.preference.security?Privacy_"

MICROPHONE = "macOS does not let NEXUS use the microphone. Allow it in System Settings, Privacy & Security, Microphone."
OTHERS = "macOS does not let NEXUS work in other programs yet. Allow it in System Settings, Privacy & Security, Accessibility."
SCREEN = "macOS does not let NEXUS see windows yet. Allow it in System Settings, Privacy & Security, Screen Recording."


class Permission(BaseModel):
    id: Id
    given: bool


def permissions() -> list[Permission]:
    """What has been answered so far. Where nobody asks, there is nothing."""
    if sys.platform != "darwin":
        return []
    return [
        Permission(id="microphone", given=hears() == _YES),
        Permission(id="accessibility", given=works_in_others()),
        Permission(id="screen", given=sees()),
    ]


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
    return "" if state == _YES else MICROPHONE


def works_in_others() -> bool:
    if sys.platform != "darwin":
        return True
    from ApplicationServices import AXIsProcessTrusted

    return bool(AXIsProcessTrusted())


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
    shown = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    others = (
        one["kCGWindowNumber"]
        for one in Quartz.CGWindowListCopyWindowInfo(shown, Quartz.kCGNullWindowID) or ()
        if not one["kCGWindowLayer"] and one["kCGWindowOwnerName"] != "NEXUS"
    )
    window = next(others, None)
    return window is not None and picture(window) is not None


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

        _run("/usr/bin/tccutil", "reset", "Accessibility", _APPLICATION)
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
