"""The switches of the computer by their everyday names, read by the rules: at once, and put back as they were.

Every switch is a pretend one, as in `test_computer.py`.
"""

import re
import subprocess
import sys
from dataclasses import replace

import pytest

from nexus.domain.language.grammar import Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.things import Context
from nexus.domain.language.types import Verb
from nexus.tools.computer import ComputerDo, ComputerParams
from tests.desk import Desk
from tests.test_natural import CATALOGUE


def read(said: str, switched: str = "") -> tuple[str, str] | None:
    """What the rules turn at these words alone, or nothing."""
    grammar = Grammar(replace(CATALOGUE, context=Context(switched=switched)))
    found = grammar.read(said)
    if [goal.verb for goal in found.goals] != [Verb.SWITCH] or not plain(grammar, found):
        return None
    return str(found.goals[0].text), found.goals[0].destination or ""


@pytest.mark.parametrize(
    ("said", "action", "value"),
    [
        ("Jarvis, turn on dark mode", "dark mode", ""),
        ("can you switch to light mode?", "light mode", ""),
        ("dark mode off", "light mode", ""),
        ("désactive le mode sombre", "light mode", ""),
        ("bghit dark mode", "dark mode", ""),
        ("شعل الدارك مود", "dark mode", ""),
        ("دير الوضع الداكن", "dark mode", ""),
        ("turn the Wi-Fi off", "wifi off", ""),
        ("tu peux couper le wifi ?", "wifi off", ""),
        ("tfi l-wifi", "wifi off", ""),
        ("طفي الويفي", "wifi off", ""),
        ("turn on bluetooth please", "bluetooth on", ""),
        ("شعل البلوتوث", "bluetooth on", ""),
        ("take a screenshot", "screenshot", ""),
        ("prends une capture d'écran", "screenshot", ""),
        ("خود ليا سكرين شوت", "screenshot", ""),
        ("empty the recycle bin", "empty recycle bin", ""),
        ("vide la corbeille", "empty recycle bin", ""),
        ("خوي لاكوربي", "empty recycle bin", ""),
        ("set the brightness to 50", "brightness", "50"),
        ("brightness 70%", "brightness", "70"),
        ("mets la luminosité à 50", "brightness", "50"),
        ("increase the brightness by 10", "brightness", "+10"),
        ("turn the brightness up", "brightness", "+20"),
        ("make the screen brighter", "brightness", "+20"),
        ("n9es dow d l'écran", "brightness", "-20"),
        ("زيد فالضو ديال ليكران", "brightness", "+20"),
    ],
)
def test_a_switch_goes_by_the_name_people_give_it(said: str, action: str, value: str) -> None:
    assert read(said) == (action, value)


@pytest.mark.parametrize(
    ("switched", "said", "action", "value"),
    [
        ("dark mode", "turn it off again", "light mode", ""),
        ("light mode", "turn it back on", "dark mode", ""),
        ("wifi off", "rallume-le", "wifi on", ""),
        ("wifi on", "طفيه", "wifi off", ""),
        ("bluetooth off", "turn it back on please", "bluetooth on", ""),
        ("brightness", "a bit more", "brightness", "+10"),
        ("brightness", "make it darker", "brightness", "-20"),
        ("brightness", "زيد شوية", "brightness", "+10"),
    ],
)
def test_it_is_the_switch_that_was_turned_last(switched: str, said: str, action: str, value: str) -> None:
    assert read(said, switched) == (action, value)


@pytest.mark.parametrize(
    "said",
    [
        # A question turns nothing, and neither does a no.
        "is the wifi on?",
        "do you prefer dark mode?",
        "don't turn on dark mode",
        "never turn off the wifi",
        "ne coupe pas le wifi",
        "ma tfich l-wifi",
        "ما تطفيش الويفي",
        # More than the switch is in it, or something else is meant.
        "add dark mode to my app",
        "make a dark mode for my website",
        "coupe le wifi du téléphone",
        "why is my wifi slow?",
        "delete the trash folder",
        "do more",
        "turn it off",
        "شعل الضو",
    ],
)
def test_what_is_no_order_to_the_computer_turns_nothing(said: str) -> None:
    assert read(said) is None


async def said(desk: Desk, text: str) -> str:
    """The next words of one conversation, and what NEXUS says to them."""
    return (await desk.ask(text, go_on=True))[1]


async def test_it_is_done_at_once_said_in_the_same_language_and_put_back(desk: Desk) -> None:
    host = desk.host
    desk.nexus.settings.update({"trust": "full", "trust_chosen": True})
    assert await said(desk, "turn on dark mode") == "Done. Dark mode is on."
    assert await said(desk, "turn it off again") == "Done. Light mode is on."
    assert host.controlled == [("dark mode", ""), ("light mode", "")]
    assert await said(desk, "coupe le wifi") == "C'est fait. Le Wi-Fi est coupé."
    assert await said(desk, "annule ça") == "Annulé. Le Wi-Fi est activé."
    assert host.switches["wifi"] == "wifi on"
    assert await said(desk, "brightness 30") == "Done. The brightness is 30%."
    assert await said(desk, "a bit more") == "Done. The brightness is 40%."
    assert await said(desk, "undo that") == "Undone. The brightness is 30%."


async def test_undone_it_is_as_it_was_and_not_the_opposite(desk: Desk) -> None:
    """Dark mode was on already. To undo the order does not turn the lights on."""
    desk.host.switches["shade"] = "dark mode"
    await said(desk, "turn on dark mode")
    await said(desk, "undo that")
    assert desk.host.controlled == [("dark mode", ""), ("dark mode", "")]


async def test_another_order_in_between_makes_it_something_else(desk: Desk) -> None:
    await said(desk, "turn on dark mode")
    await said(desk, "what time is it?")
    await said(desk, "turn it off")
    assert desk.host.controlled == [("dark mode", "")]


def test_what_a_phone_would_lose_the_computer_by_needs_the_same_leave_as_switching_it_off() -> None:
    tool = ComputerDo()
    assert tool.from_a_phone(ComputerParams(action="wifi off")) == "power"
    assert tool.from_a_phone(ComputerParams(action="dark mode")) == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
@pytest.mark.parametrize(("value", "expected"), [("50", (60, 50, 50)), ("+20", (60, 80, 80)), ("-90", (60, 0, 0))])
def test_the_brightness_is_worked_out_on_a_pretend_screen(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: tuple[int, int, int]
) -> None:
    """The script itself, in the PowerShell of Windows. The two commands that reach the screen are replaced in it."""
    from nexus.infrastructure.hosts import windows_control as windows

    pretend = """
    $script:level = 60
    function Get-CimInstance { [CmdletBinding()] param($Namespace, $ClassName) [pscustomobject]@{ CurrentBrightness = $script:level } }
    function Invoke-CimMethod { [CmdletBinding()] param([Parameter(ValueFromPipeline)]$InputObject, $MethodName, $Arguments)
      $script:level = [int]$Arguments.Brightness }
    """
    real = windows._powershell
    monkeypatch.setattr(windows, "_powershell", lambda script: real(pretend + script))
    assert windows.set_brightness(value) == expected


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
def test_the_script_for_the_radios_can_be_read() -> None:
    """Read and not run: it would turn the Wi-Fi of whoever runs these tests."""
    from nexus.infrastructure.hosts import windows_control as windows

    script = windows._RADIO % {"kind": "WiFi", "state": "On"}
    read = "$errors = $null; $null = [System.Management.Automation.Language.Parser]::ParseInput([Console]::In.ReadToEnd(), [ref]$null, [ref]$errors); $errors.Count"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", read],
        input=script,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert re.fullmatch(r"0", done.stdout.strip())
