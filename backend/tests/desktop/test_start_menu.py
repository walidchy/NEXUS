"""A trial: who has the front while the Start menu closes and another window is brought there."""
import ctypes, time
from pathlib import Path

import pytest
from nexus.bootstrap import Nexus
from tests.desktop.help import on_windows, showing

pytestmark = on_windows


@pytest.mark.parametrize("round", range(6))
def test_who_has_the_front(program: list[str], form: Path, desk: Nexus, round: int) -> None:
    from nexus.infrastructure.hands.windows import _OVER_ALL, _process, _program
    user32, hands = ctypes.WinDLL("user32"), desk.box.hands
    window = hands.target("Registration")
    def front() -> str:
        now = user32.GetForegroundWindow()
        return "the form" if now == window.id else f"{_program(_process(now))}:{now}" if now else "nobody"
    with showing(program, form, "binder"):
        over = next(one for one in hands.windows() if "Binder" in one.title)
        hands.show(over.id, "focus"); time.sleep(0.7)
        before = front()
        for way in (0, 2): user32.keybd_event(0x5B, 0, way, 0)
        began = time.monotonic()
        while _program(_process(user32.GetForegroundWindow())).casefold() not in _OVER_ALL and time.monotonic() - began < 5: time.sleep(0.02)
        opened = front(); took = time.monotonic() - began; time.sleep([0.05, 0.3, 1.0][round % 3])
        began = time.monotonic(); hands.show(window.id, "focus"); shown = time.monotonic() - began
        seen, last = [], ""
        while time.monotonic() - began < 3:
            if (now := front()) != last: seen.append(f"{time.monotonic() - began:.2f} {now}"); last = now
            time.sleep(0.01)
        print(f"\nround {round}: before={before} opened={opened} after {took:.2f} s; show took {shown:.2f} s; then {seen}")
    assert last == "the form", seen
