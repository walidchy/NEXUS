"""A trial: who has the front after a window was brought past the Start menu that is open since the login."""
import ctypes, time
from pathlib import Path

from nexus.bootstrap import Nexus
from tests.desktop.help import on_windows

pytestmark = on_windows


def test_who_has_the_front(form: Path, desk: Nexus) -> None:
    from nexus.infrastructure.hands.windows import _process, _program
    user32, hands = ctypes.WinDLL("user32"), desk.box.hands
    until = time.monotonic() + 30
    while not any(one.title == "Registration" for one in hands.windows()) and time.monotonic() < until: time.sleep(0.2)
    window = hands.target("Registration")
    def front() -> str:
        now = user32.GetForegroundWindow()
        return "the form" if now == window.id else f"{_program(_process(now))}:{now}" if now else "nobody"
    seen, last, before = [], "", front()
    began = time.monotonic(); hands.show(window.id, "focus"); shown = time.monotonic() - began
    while time.monotonic() - began < 6:
        if (now := front()) != last: seen.append(f"{time.monotonic() - began:.2f} {now}"); last = now
        time.sleep(0.01)
    print(f"\nround: before={before}; show took {shown:.2f} s; then {seen}")
    assert last == "the form", seen
