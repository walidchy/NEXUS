"""Reading and operating the windows of other applications."""

import sys

from nexus.infrastructure.hands.base import Control, Hands, HandsError, NoHands, Window

__all__ = ["Control", "Hands", "HandsError", "NoHands", "Window", "current_hands"]


def current_hands() -> Hands:
    if sys.platform == "win32":
        from nexus.infrastructure.hands.windows import WindowsHands

        return WindowsHands()
    return NoHands()
