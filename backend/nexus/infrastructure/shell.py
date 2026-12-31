"""What the service tells the desktop window that started it, one JSON line at a time.

The window owns the screen. The service only says that it is needed: NEXUS was called, or is resting again.
"""

import json
import sys
import threading
from typing import Any, TextIO


class Shell:
    def __init__(self, out: TextIO | None = None) -> None:
        """Without a window, in a browser or a terminal, nothing is sent."""
        self._out, self._lock = out, threading.Lock()
        self._microphone: tuple[bool, str] | None = None
        self._phone: tuple[bool, int] | None = None

    def attach(self, out: TextIO | None = None) -> None:
        self._out = out or sys.stdout

    @property
    def attached(self) -> bool:
        return self._out is not None

    def summon(self, view: str) -> None:
        self._tell(do="summon", view=view)

    def dismiss(self, everything: bool = False, asked: bool = False) -> None:
        """The small window leaves by itself. `everything` closes the large one too, as its own button does. `asked` says that
        the user sent it to rest: then it goes also while the mouse lies on it."""
        self._tell(do="dismiss", everything=everything, asked=asked)

    def microphone(self, open: bool, mode: str) -> None:
        """For the icon near the clock, which shows it even when every window is closed."""
        if (open, mode) != self._microphone:
            self._microphone = (open, mode)
            self._tell(do="microphone", open=open, mode=mode)

    def phone(self, open: bool, watching: int) -> None:
        """For the icon near the clock: a door that is open, or a phone that watches, is never a surprise."""
        if (open, watching) != self._phone:
            self._phone = (open, watching)
            self._tell(do="phone", open=open, watching=watching)

    def configure(self, shortcut: str, stop_shortcut: str, start_with_system: bool) -> None:
        self._tell(do="configure", shortcut=shortcut, stop_shortcut=stop_shortcut, start_with_system=start_with_system)

    def point_soon(self) -> None:
        """A model looks at a window, and will use something in it in a moment. The pointer has a small window of its own, and
        that takes a second to be made."""
        self._tell(do="point_soon")

    def point(self, left: int, top: int, width: int, height: int, glides: bool = True) -> None:
        """What is about to be used, in points of the screen. The pointer of NEXUS goes there, also while every window of
        NEXUS is closed."""
        self._tell(do="point", left=left, top=top, width=width, height=height, glides=glides)

    def install(self, path: str, sha256: str) -> None:
        """An update the user has just confirmed. The window compares the digest once more and starts it."""
        self._tell(do="install", path=path, sha256=sha256)

    def _tell(self, **message: Any) -> None:
        if self._out is None:
            return
        with self._lock:
            try:
                self._out.write(json.dumps(message) + "\n")
                self._out.flush()
            except (OSError, ValueError):
                self._out = None  # the window is gone, and the service is about to end
