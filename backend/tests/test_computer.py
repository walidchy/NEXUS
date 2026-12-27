"""The computer's own switches, and an e-mail that waits to be sent.

Every switch here is a pretend one. Nothing in this file may turn a real one: these tests are run on people's own
computers, and a real recycle bin that was emptied by a test does not come back.
"""

from datetime import datetime
from pathlib import Path
from typing import get_args
from urllib.parse import parse_qs, urlparse

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.plan import Risk, StepState
from nexus.tools import computer
from nexus.tools.base import ToolError
from nexus.tools.computer import Action, ComputerDo, ComputerParams, seconds_until
from tests.fakes import FakeHost
from tests.test_general_tools import use

LATE = datetime(2026, 12, 27, 22, 30, 15)


@pytest.fixture
def free(nexus: Nexus) -> Nexus:
    nexus.settings.update({"trust": "full", "trust_chosen": True})
    return nexus


@pytest.mark.parametrize(
    ("said", "seconds"),
    [
        ("", 30),
        ("10", 600),
        ("in 45 minutes", 2700),
        ("0", 30),
        ("2h", 7200),
        ("23:00", 29 * 60 + 45),
        ("11 pm", 29 * 60 + 45),
        ("à 23h00", 29 * 60 + 45),
        ("7:15", 8 * 3600 + 44 * 60 + 45),  # tomorrow morning
        ("12 am", 3600 + 29 * 60 + 45),
    ],
)
def test_when_it_is_to_happen(said: str, seconds: int) -> None:
    assert seconds_until(said, LATE) == seconds


@pytest.mark.parametrize("said", ["tonight", "25:00", "11:75", "-5"])
def test_what_is_no_time_is_said(said: str) -> None:
    with pytest.raises(ToolError, match="is no time"):
        seconds_until(said, LATE)


async def test_a_switch_is_turned_and_looked_at_again(free: Nexus, host: FakeHost) -> None:
    step = await use(free, "computer.do", action="dark mode")
    assert step.state is StepState.DONE and step.decision == "allow"
    assert host.controlled == [("dark mode", "")] and [item.ok for item in step.evidence] == [True]
    await use(free, "computer.do", action="brightness", value="50 %")
    assert host.controlled[-1] == ("brightness", "50")
    step = await use(free, "computer.do", action="brightness", value="a lot")
    assert step.state is StepState.FAILED and "from 0 to 100" in str(step.error)
    host.refuse = "This computer has no Wi-Fi that Windows can switch."
    step = await use(free, "computer.do", action="wifi off")
    assert step.state is StepState.FAILED and str(step.error).startswith("This computer has no Wi-Fi")


def test_what_may_lose_work_is_asked_in_every_access_level() -> None:
    risks = {action: ComputerDo().risk_of(ComputerParams(action=action)) for action in get_args(Action)}
    asked = {action for action, risk in risks.items() if risk is Risk.DESTRUCTIVE}
    assert asked == {"sleep", "shut down", "restart", "empty recycle bin"}
    assert risks["lock"] is Risk.LOW and risks["screenshot"] is Risk.SENSITIVE


async def test_a_wallpaper_is_a_picture_that_is_there(free: Nexus, host: FakeHost, home: Path) -> None:
    (home / "Desktop" / "sea.jpg").write_bytes(b"x")
    (home / "Desktop" / "notes.txt").write_text("x")
    step = await use(free, "computer.do", action="wallpaper", value="sea.jpg")
    assert step.state is StepState.DONE and host.controlled == [("wallpaper", str(home / "Desktop" / "sea.jpg"))]
    for wrong, problem in (
        ("Desktop/none.png", "does not exist"),
        ("Desktop/notes.txt", "is not a picture"),
        ("", "which picture"),
    ):
        step = await use(free, "computer.do", action="wallpaper", value=wrong)
        assert step.state is StepState.FAILED and problem in str(step.error)


async def test_a_screenshot_is_a_file_that_can_be_taken_back(
    free: Nexus, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(computer, "picture_of_the_screen", lambda path: path.write_bytes(b"png"))
    step = await use(free, "computer.do", action="screenshot")
    saved = Path(step.data["path"])
    assert saved.parent == home / "Pictures" / "Screenshots" and saved.read_bytes() == b"png"
    step = await use(free, "computer.do", action="screenshot", value="Desktop")
    assert Path(step.data["path"]).parent == home / "Desktop"
    await free.registry.get("computer.do").undo(step.data["undo"], free.box)
    assert not Path(step.data["path"]).exists()


async def test_an_email_is_written_and_left_to_the_user_to_send(free: Nexus, host: FakeHost) -> None:
    text = "Hello Sara,\n\nI will be 10 minutes late & sorry.\nWalid"
    step = await use(free, "mail.draft", to="sara@example.org", subject="Late? Yes", text=text)
    assert step.state is StepState.DONE and "It is not sent" in step.told
    opened = urlparse(host.opened[-1])
    assert (opened.scheme, opened.path) == ("mailto", "sara@example.org")
    assert parse_qs(opened.query) == {"subject": ["Late? Yes"], "body": [text.replace("\n", "\r\n")]}
    # Nobody can add a second reader, or a field of their own, by way of the address.
    for address in ("a@b.org,c@d.org", "a@b.org?bcc=c@d.org", "nobody"):
        step = await use(free, "mail.draft", to=address, text="x")
        assert step.state is StepState.FAILED and "is not an e-mail address" in str(step.error)
    assert len(host.opened) == 1
