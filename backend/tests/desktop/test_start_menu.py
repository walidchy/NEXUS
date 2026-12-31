"""A trial: which window lies on top after another one was brought past the open Start menu, and what helps."""
import ctypes, time
from ctypes import wintypes
from pathlib import Path

import pytest
from nexus.bootstrap import Nexus
from tests.desktop.help import on_windows, showing

pytestmark = on_windows


@pytest.mark.parametrize("round", range(12))
def test_which_lies_on_top(program: list[str], form: Path, desk: Nexus, round: int) -> None:
    from nexus.infrastructure.hands.windows import _OVER_ALL, _process, _program
    user32, hands = ctypes.WinDLL("user32"), desk.box.hands
    window = hands.target("Registration")
    names = {window.id: "FORM"}
    def top() -> str:
        one = hands.windows()[0]; return names.get(one.id, one.title[-14:])
    def front() -> str:
        now = user32.GetForegroundWindow(); return names.get(now, _program(_process(now)) if now else "nobody")
    def watch(seconds: float) -> list[str]:
        seen, last, began = [], None, time.monotonic()
        while time.monotonic() - began < seconds:
            if (now := (front(), top())) != last: seen.append(f"{time.monotonic() - began:.2f} keys={now[0]} top={now[1]}"); last = now
            time.sleep(0.01)
        return seen
    with showing(program, form, "binder"):
        over = next(one for one in hands.windows() if "Binder" in one.title); names[over.id] = "OTHER"
        hands.show(over.id, "focus"); time.sleep(0.7)
        for way in (0, 2): user32.keybd_event(0x5B, 0, way, 0)
        began = time.monotonic()
        while _program(_process(user32.GetForegroundWindow())).casefold() not in _OVER_ALL and time.monotonic() - began < 5: time.sleep(0.02)
        time.sleep(1.0); print(f"\nround {round}: opened, keys={front()} top={top()}")
        way = round % 4
        if way == 3:
            for up in (0, 2): user32.keybd_event(0x1B, 0, up, 0)
            print("   escape alone:", watch(1.2))
        began = time.monotonic(); hands.show(window.id, "focus"); print(f"   show took {time.monotonic() - began:.2f} s:", watch(0.8))
        if way == 1: print("   SetWindowPos:", user32.SetWindowPos(wintypes.HWND(window.id), wintypes.HWND(0), 0, 0, 0, 0, 0x0013), watch(0.5))
        if way == 2: print("   BringWindowToTop:", user32.BringWindowToTop(wintypes.HWND(window.id)), watch(0.5))
        if way == 0: hands.show(window.id, "focus"); print("   show again:", watch(0.5))


def test_the_first_menu_of_all(form: Path, desk: Nexus) -> None:
    pass
