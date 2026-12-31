"""A Mac itself: the picture behind the windows, brightness, Bluetooth, the keys for music, and the lock.

The first is asked of AppKit. The others have no command and no public way in, so they go through the libraries that the
menu of macOS uses. Where one of them is not there, or answers with an error, the user is told so. None needs an
administrator.
"""

import ctypes
import sys
import time
from pathlib import Path

import Quartz
from AppKit import NSEvent, NSScreen, NSSystemDefined, NSWorkspace
from Foundation import NSURL

from nexus.infrastructure.hosts.base import HostError

assert sys.platform == "darwin"

_PRIVATE = "/System/Library/PrivateFrameworks"
_MUSIC = {"play": 16, "next": 17, "previous": 18}


def _library(path: str) -> ctypes.CDLL:
    try:
        return ctypes.CDLL(path)
    except OSError as error:
        raise HostError("This version of macOS does not let NEXUS do that.") from error


def wallpaper() -> str:
    """Where the picture behind the windows is."""
    shown = NSWorkspace.sharedWorkspace().desktopImageURLForScreen_(NSScreen.mainScreen())
    return str(shown.path()) if shown else ""


def set_wallpaper(picture: str) -> bool:
    shown, space = NSURL.fileURLWithPath_(picture), NSWorkspace.sharedWorkspace()
    for screen in NSScreen.screens():
        done, error = space.setDesktopImageURL_forScreen_options_error_(shown, screen, {}, None)
        if not done:
            raise HostError(f"macOS could not show {Path(picture).name}: {error}.")
    return Path(wallpaper()) == Path(picture)


def set_brightness(value: str) -> tuple[int, int, int]:
    """`50`, or `+20` and `-20` from where it is. Returns what it was, what was asked for, and what it is."""
    library = _library(f"{_PRIVATE}/DisplayServices.framework/DisplayServices")
    screen, level = ctypes.c_uint32(Quartz.CGMainDisplayID()), ctypes.c_float()

    def now() -> int:
        if library.DisplayServicesGetBrightness(screen, ctypes.byref(level)):
            raise HostError("This screen does not let the Mac change its brightness. It has buttons of its own.")
        return round(100 * level.value)

    before = now()
    wanted = max(0, min(100, before + int(value) if value[0] in "+-" else int(value)))
    if library.DisplayServicesSetBrightness(screen, ctypes.c_float(wanted / 100)):
        raise HostError("macOS did not change the brightness.")
    time.sleep(0.4)
    return before, wanted, now()


def set_bluetooth(on: bool) -> tuple[bool, bool]:
    """Says whether it was on, and whether it is now as it was asked for."""
    library = _library("/System/Library/Frameworks/IOBluetooth.framework/IOBluetooth")
    before = bool(library.IOBluetoothPreferenceGetControllerPowerState())
    library.IOBluetoothPreferenceSetControllerPowerState(int(on))
    for _ in range(20):
        if bool(library.IOBluetoothPreferenceGetControllerPowerState()) == on:
            return before, True
        time.sleep(0.1)
    return before, False


def lock() -> None:
    if _library(f"{_PRIVATE}/login.framework/Versions/Current/login").SACLockScreenImmediate():
        raise HostError("macOS could not lock the computer.")


def media_key(key: str) -> None:
    """The keys for music are no letters. macOS sends them as an event of its own kind, first down and then up."""
    for state in (0xA, 0xB):
        event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            NSSystemDefined, (0, 0), state << 8, 0, 0, None, 8, (_MUSIC[key] << 16) | (state << 8), -1
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())
