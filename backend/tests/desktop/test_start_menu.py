"""A trial: which window lies on top after one was brought past the Start menu that is open since the login."""
import ctypes, time
from pathlib import Path

from nexus.bootstrap import Nexus
from tests.desktop.help import on_windows

pytestmark = on_windows


def test_a_first_menu_of_all(form: Path, desk: Nexus) -> None:
    from nexus.infrastructure.hands.windows import _process, _program
    user32, hands = ctypes.WinDLL("user32"), desk.box.hands
    window = hands.target("Registration")
    def state() -> tuple[str, str]:
        one, now = hands.windows()[0], user32.GetForegroundWindow()
        return "FORM" if now == window.id else _program(_process(now)) if now else "nobody", "FORM" if one.id == window.id else one.title[-16:]
    before, began = state(), time.monotonic()
    hands.show(window.id, "focus"); shown = time.monotonic() - began; seen, last = [], None
    while time.monotonic() - began < 4:
        if (now := state()) != last: seen.append(f"{time.monotonic() - began:.2f} keys={now[0]} top={now[1]}"); last = now
        time.sleep(0.01)
    print(f"\nround: before={before}; show took {shown:.2f} s; then {seen}")
    assert last == ("FORM", "FORM"), seen
