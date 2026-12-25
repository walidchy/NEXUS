"""NEXUS operating a real Windows program: finding its fields, typing, pressing and checking.

It moves the real mouse and keyboard, so it runs only where that is expected.
"""

import contextlib
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from nexus.bootstrap import Nexus, build
from nexus.domain.plan import PlanState, Risk, StepState
from tests.fakes import FakeHost

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("NEXUS_DESKTOP_TESTS"),
    reason="needs a Windows desktop and NEXUS_DESKTOP_TESTS=1",
)

FORM = r"""
using System; using System.IO; using System.Windows.Forms;
public class Registration : Form {
  public Registration(string folder) {
    Text = "Registration"; Width = 420; Height = 260; StartPosition = FormStartPosition.CenterScreen;
    var name = new TextBox { AccessibleName = "Full name", Left = 24, Top = 24, Width = 300 };
    var keep = new Button { Text = "Keep", Left = 24, Top = 70, Width = 100 };
    var send = new Button { Text = "Send", Left = 140, Top = 70, Width = 100 };
    keep.Click += (s, e) => File.WriteAllText(Path.Combine(folder, "kept.txt"), name.Text);
    send.Click += (s, e) => File.WriteAllText(Path.Combine(folder, "sent.txt"), name.Text);
    Controls.AddRange(new Control[] { name, keep, send });
  }
  [STAThread] static void Main(string[] given) { Application.Run(new Registration(given[0])); }
}
"""


@pytest.fixture(scope="module")
def program(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("program")
    (folder / "form.cs").write_text(FORM)
    built = folder / "registration.exe"
    subprocess.run(
        [
            "powershell", "-NoProfile", "-Command",
            f"Add-Type -Path '{folder / 'form.cs'}' -ReferencedAssemblies System.Windows.Forms,System.Drawing "
            f"-OutputAssembly '{built}' -OutputType WindowsApplication",
        ],
        check=True,
    )  # fmt: skip
    return built


@pytest.fixture
def form(program: Path, tmp_path: Path) -> Iterator[Path]:
    running = subprocess.Popen([str(program), str(tmp_path)])
    time.sleep(2)
    yield tmp_path
    running.kill()


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Nexus]:
    host = FakeHost()
    app = build(tmp_path / "data", host=host, applications=host.applications())
    app.settings.update({"desktop_control": True})
    yield app
    app.database.close()


async def carry_out(desk: Nexus, order: str) -> object:
    from nexus.security import Approval

    reply = await desk.operator.submit(order)
    assert reply.plan is not None, reply.message["text"]
    plan = desk.runner.find(reply.plan["id"])
    assert plan is not None
    for _ in range(400):
        import asyncio

        await asyncio.sleep(0.05)
        for step in plan.waiting:
            desk.runner.answer(plan.id, step.id, Approval(choice="once", fingerprint=step.fingerprint))
        if desk.runner.find(plan.id) is None:
            break
    await desk.operator.wait()
    return plan


async def test_a_form_is_filled_and_kept(form: Path, desk: Nexus) -> None:
    typed = await carry_out(desk, 'type "Walid Chyboub" in the full name box')
    assert typed.state is PlanState.COMPLETED, [step.error for step in typed.steps]  # type: ignore[attr-defined]
    pressed = await carry_out(desk, "click Keep")
    assert pressed.state is PlanState.COMPLETED, [step.error for step in pressed.steps]  # type: ignore[attr-defined]
    time.sleep(0.5)
    assert (form / "kept.txt").read_text() == "Walid Chyboub"


async def test_send_is_confirmed_every_time(form: Path, desk: Nexus) -> None:
    reply = await desk.operator.submit("click Send")
    assert reply.plan is not None, reply.message["text"]
    step = desk.runner.find(reply.plan["id"]).steps[0]  # type: ignore[union-attr]
    assert step.risk is Risk.DESTRUCTIVE
    assert not step.rememberable
    await desk.runner.cancel(reply.plan["id"])
    await desk.operator.wait()
    assert step.state is StepState.CANCELLED
    assert not (form / "sent.txt").exists()


async def test_the_controls_of_the_window_are_read(form: Path, desk: Nexus) -> None:
    window = desk.box.hands.target("Registration")
    names = {control.name: control.role for control in desk.box.hands.controls(window.id)}
    assert names["Full name"] == "edit"
    assert names["Keep"] == names["Send"] == "button"


# -- opening real programs ------------------------------------------------------------------------


def _running(files: tuple[str, ...]) -> set[int]:
    import psutil

    found: set[int] = set()
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").casefold() in files:
            found.add(process.pid)
    return found


@pytest.mark.parametrize("said", ["open notepad", "ouvre le bloc-notes", "Open Calculator"])
async def test_a_program_of_windows_really_starts(tmp_path: Path, said: str) -> None:
    """The real host, the real list of Windows, and a process that is there afterwards."""
    import psutil

    from nexus.domain.language.known import program_of
    from nexus.infrastructure.hosts.windows import WindowsHost

    host = WindowsHost()
    app = build(tmp_path / "data", host=host, applications=host.applications())
    files = ("notepad.exe",) if "calc" not in said.casefold() else ("calculatorapp.exe", "win32calc.exe", "calc.exe")
    before = _running(files)
    try:
        reply = await app.operator.submit(said)
        assert reply.plan is not None, reply.message["text"]
        await app.operator.wait()
        plan = app.plans.recent(1)[0]
        assert plan.state is PlanState.COMPLETED, plan.reply
        opened = next(one for one in app.box.applications if one.id == plan.steps[0].params["app"])
        known = program_of(opened.file, opened.package, opened.name)
        assert known is not None
        started: set[int] = set()
        for _ in range(60):
            started = _running(files) - before
            if started:
                break
            time.sleep(0.25)
        assert started, f"NEXUS said it opened {opened.name} ({opened.path}), and none of {files} is running"
    finally:
        for pid in _running(files) - before:
            with contextlib.suppress(psutil.Error):
                psutil.Process(pid).kill()
        app.database.close()
