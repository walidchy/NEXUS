import asyncio
import os
import shutil
import socket
import sys
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

# The computer of these tests is one with Windows, whichever one they run on: its programs have the names from there. Only
# what works with real programs works with those that are here.
if not os.environ.get("NEXUS_DESKTOP_TESTS"):
    os.environ["NEXUS_WORDS_OF"] = "win32"

from nexus.bootstrap import Nexus, build
from nexus.domain.plan import Plan, StepState
from nexus.providers import line
from nexus.security import Approval
from tests.desk import Desk
from tests.fakes import FakeHands, FakeHost, FakeWeb, ScriptedModel

SERVER = """
import http.server, socketserver, sys
print("starting", flush=True)
class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):  # without the name of the computer, for which a Mac asks the network for half a minute
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address
class Quiet(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"hello")
    def log_message(self, *a): pass
Server(("127.0.0.1", int(sys.argv[1])), Quiet).serve_forever()
"""


@pytest.fixture(autouse=True)
def _no_surprises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A test never touches the real home folder, keyring or data."""
    home = tmp_path / "home"
    for name in ("Documents", "Downloads", "Desktop"):
        (home / name).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")
    for name in ("NEXUS_HOME", "NEXUS_TOKEN", *(f"NEXUS_{key}_KEY" for key in ("MODEL", "CLAUDE", "OPENAI", "GEMINI"))):
        monkeypatch.delenv(name, raising=False)
    # A request that was lost is sent again as often as ever, and without the pauses in between.
    monkeypatch.setattr(line, "PAUSES", (0.0,) * len(line.PAUSES))


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


@pytest.fixture
def host() -> FakeHost:
    return FakeHost()


@pytest.fixture
def hands() -> FakeHands:
    return FakeHands()


@pytest.fixture
async def nexus(tmp_path: Path, host: FakeHost, hands: FakeHands) -> AsyncIterator[Nexus]:
    app = build(tmp_path / "data", host=host, hands=hands, applications=host.applications(), web=FakeWeb())
    yield app
    for plan in app.runner.active:
        await app.runner.cancel(plan.id)
    await app.operator.wait()
    await app.supervisor.stop_all()
    app.database.close()


@pytest.fixture
async def desk(tmp_path: Path, home: Path) -> AsyncIterator[Desk]:
    model, host, web = ScriptedModel(), FakeHost(), FakeWeb()
    nexus = build(
        tmp_path / "data", host=host, hands=FakeHands(), model=model, applications=host.applications(), web=web
    )
    nexus.settings.update({"trust": "full", "trust_chosen": True})
    yield Desk(nexus, model, host, web, home)
    for plan in nexus.runner.active:
        await nexus.runner.cancel(plan.id)
    await nexus.operator.wait()
    await nexus.supervisor.stop_all()
    nexus.database.close()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def port() -> int:
    return free_port()


@pytest.fixture
def shop(tmp_path: Path, nexus: Nexus) -> str:
    """A project whose backend and frontend are real, tiny web servers."""
    folder = tmp_path / "code" / "shop"
    (folder / "api").mkdir(parents=True)
    (folder / "README.md").write_text("# Shop\n\nSells tea.\n")
    (folder / "server.py").write_text(SERVER)
    project = nexus.scan(folder.parent)
    assert project == []  # no manifest yet
    (folder / "requirements.txt").write_text("flask\n")
    nexus.scan(folder.parent)
    for role in ("backend", "frontend"):
        number = free_port()
        nexus.projects.edit_task("shop", role, [sys.executable, "server.py", str(number)], str(folder), number)
    return "shop"


Drive = Callable[..., "asyncio.Future[Plan]"]


@pytest.fixture
def drive(nexus: Nexus) -> Callable[..., object]:
    """Give an order, answer every question the same way, and return the finished plan."""

    async def go(text: str, choice: str = "once", channel: str = "typed", limit: float = 30) -> Plan:
        reply = await nexus.operator.submit(text, channel=channel)
        assert reply.plan is not None, reply.message["text"]
        id = reply.plan["id"]
        async with asyncio.timeout(limit):
            while nexus.operator.busy:
                plan = nexus.runner.find(id)
                for step in plan.steps if plan else ():
                    if step.state is StepState.WAITING:
                        nexus.runner.answer(id, step.id, Approval(choice=choice, fingerprint=step.fingerprint))
                await asyncio.sleep(0.01)
        finished = nexus.plans.get(id)
        assert finished is not None
        return finished

    return go


needs_postgres = pytest.mark.skipif(
    not (
        shutil.which("pg_ctl") or list(Path("/usr/lib/postgresql").glob("*/bin/pg_ctl"))
        if Path("/usr/lib/postgresql").exists()
        else shutil.which("pg_ctl")
    ),
    reason="PostgreSQL is not installed here",
)
