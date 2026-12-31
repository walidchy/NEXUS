"""How often the computer is measured and for whom, and what NEXUS itself takes of it."""

import asyncio
import contextlib
import shutil
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import psutil
import pytest

from nexus.api.app import create_app
from nexus.application import diagnostics
from nexus.application import monitor as module
from nexus.bootstrap import Nexus
from nexus.infrastructure import machine
from nexus.infrastructure.machine import Machine, Part, ProcessView

TOKEN = "t" * 43


@pytest.fixture
async def client(nexus: Nexus) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(create_app(nexus, TOKEN))
    headers = {"authorization": f"Bearer {TOKEN}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5000", headers=headers) as found:
        yield found


async def test_a_window_that_cannot_be_seen_is_nobody_who_watches(nexus: Nexus) -> None:
    monitor = nexus.monitor
    assert not monitor.watched
    async with nexus.bus.subscribe(watching=True):  # the large window
        assert monitor.watched
        monitor.windows_hidden(1)
        assert not monitor.watched
        async with nexus.bus.subscribe(watching=True):  # a phone, or a second window that is on the screen
            assert monitor.watched
            monitor.windows_hidden(2)
            assert not monitor.watched
        monitor.windows_hidden(0)
        assert monitor.watched


async def test_whoever_comes_back_does_not_wait_for_the_next_reading(nexus: Nexus) -> None:
    monitor = nexus.monitor
    async with nexus.bus.subscribe(watching=True):
        monitor.windows_hidden(1)
        watching = asyncio.create_task(monitor.watch())
        try:
            await asyncio.sleep(1.5)
            resting = len(monitor.history)
            assert resting == 1, "a hidden window is measured for every ten seconds"
            monitor.windows_hidden(0)
            async with asyncio.timeout(module.WATCHED / 2):
                while len(monitor.history) == resting:
                    await asyncio.sleep(0.01)
        finally:
            watching.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watching


async def test_the_shell_says_how_many_windows_are_hidden(nexus: Nexus, client: httpx.AsyncClient) -> None:
    async with nexus.bus.subscribe(watching=True):
        assert (await client.put("/api/machine/windows", json={"hidden": 1})).status_code == 204
        assert not nexus.monitor.watched
        assert (await client.put("/api/machine/windows", json={"hidden": 0})).status_code == 204
        assert nexus.monitor.watched
        for odd in ({"hidden": -1}, {"hidden": "some"}, {}, {"hidden": 1, "more": True}):
            assert (await client.put("/api/machine/windows", json=odd)).status_code == 422


# -- what NEXUS itself takes ----------------------------------------------------------------------


class Pretend:
    """A process with a name, and seconds of the processor that a test hands out."""

    def __init__(self, pid: int, name: str, *children: "Pretend") -> None:
        self.pid, self._name, self._children, self.spent = pid, name, children, 0.0
        self.above: Pretend | None = None
        for child in children:
            child.above = self

    def name(self) -> str:
        return self._name

    def parent(self) -> "Pretend | None":
        return self.above

    def children(self, recursive: bool = False) -> "list[Pretend]":
        below = [one for child in self._children for one in child.children(True)] if recursive else []
        return [*self._children, *below]

    def oneshot(self) -> contextlib.AbstractContextManager[None]:
        return contextlib.nullcontext()

    def cpu_times(self) -> object:
        return _Times(self.spent)

    def memory_info(self) -> object:
        return _Memory(self.pid * 1_000_000)


class _Times:
    def __init__(self, spent: float) -> None:
        self.user, self.system = spent * 0.75, spent * 0.25


class _Memory:
    def __init__(self, rss: int) -> None:
        self.rss = rss


def pretend(monkeypatch: pytest.MonkeyPatch, me: Pretend) -> None:
    monkeypatch.setattr(machine.psutil, "Process", lambda pid=None: me)
    monkeypatch.setattr(machine.psutil, "cpu_count", lambda logical=True: 12)
    monkeypatch.setattr(machine, "_pages_of", lambda window: [])  # a Mac is asked for these, and has no pretend ones


def test_the_window_the_service_and_the_models_are_nexus_and_what_it_runs_for_the_user_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = Pretend(6, "node.exe", Pretend(7, "node.exe"))  # “start the frontend of shop”
    service = Pretend(4, "nexus-service.exe", Pretend(5, "llama-server.exe"), server)
    web = Pretend(2, "msedgewebview2.exe", Pretend(3, "msedgewebview2.exe"))
    Pretend(8, "explorer.exe", Pretend(1, "NEXUS.exe", web, service))
    pretend(monkeypatch, service)
    found = {pid: part for pid, (part, _) in machine.own_processes().items()}
    assert found == {1: "window", 2: "window", 3: "window", 4: "service", 5: "model"}


def test_started_from_a_terminal_there_is_no_window(monkeypatch: pytest.MonkeyPatch) -> None:
    service = Pretend(4, "python3.13", Pretend(5, "llama-server"))
    Pretend(8, "bash", Pretend(9, "vim"), service)
    pretend(monkeypatch, service)
    assert {pid: part for pid, (part, _) in machine.own_processes().items()} == {4: "service", 5: "model"}


def test_a_helper_on_a_mac_has_the_name_of_its_program(monkeypatch: pytest.MonkeyPatch) -> None:
    """“com.apple.WebKit.WebContent uses the most” is no answer for anybody. It was a page in Safari."""
    named = {
        "Google Chrome": "Google Chrome",
        "Google Chrome Helper (Renderer)": "Google Chrome",
        "Code Helper (Plugin)": "Code",
        "com.apple.WebKit.WebContent": "Safari",
        "plugin-container": "Safari",
        "node": "node",  # started from a terminal, for which macOS holds that one responsible
    }
    monkeypatch.setattr(machine.psutil, "Process", lambda pid: Pretend(pid, "Safari"))
    monkeypatch.setattr(machine, "_responsible", lambda pid: 700)
    monkeypatch.setattr(machine.sys, "platform", "darwin")
    assert {name: machine._program(name, 7) for name in named} == named
    monkeypatch.setattr(machine.sys, "platform", "win32")
    assert machine._program("Steam Helper", 7) == "Steam Helper"


@pytest.mark.parametrize(("answer", "whose"), [(700, 700), (-1, 7), (0, 7)])
def test_nobody_is_responsible_for_a_process_that_has_just_ended(
    monkeypatch: pytest.MonkeyPatch, answer: int, whose: int
) -> None:
    system = SimpleNamespace(responsibility_get_pid_responsible_for_pid=lambda pid: answer)
    monkeypatch.setattr(machine.ctypes, "CDLL", lambda name: system)
    assert machine._responsible(7) == whose


def test_what_nexus_takes_is_a_share_of_the_whole_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    engine, service = Pretend(5, "llama-server.exe"), Pretend(4, "nexus-service.exe")
    service._children = (engine,)
    pretend(monkeypatch, service)
    now = [100.0]
    monkeypatch.setattr(machine.time, "monotonic", lambda: now[0])

    def sleep(seconds: float) -> None:
        now[0] += seconds
        engine.spent += 6 * seconds  # six threads of twelve write
        service.spent += 0.12 * seconds

    monkeypatch.setattr(machine.time, "sleep", sleep)
    engine.spent = 5000.0  # a day of work before anybody asked
    measured = Machine.__new__(Machine)
    measured._spent, measured._looked, measured._parts = {}, -machine._STALE, []
    measured._looking = machine.threading.Lock()
    first = measured.own()
    assert [(part.part, part.cpu) for part in first] == [("service", 1.0), ("model", 50.0)]
    assert [part.memory_bytes for part in first] == [4_000_000, 5_000_000]
    now[0] += 0.1
    assert measured.own() is first, "two screens that ask at once do not halve the time between two looks"
    now[0] += 3
    assert [(part.part, part.cpu) for part in measured.own()] == [("service", 0.0), ("model", 0.0)]


@pytest.fixture
def engine(tmp_path: Path) -> Iterator["subprocess.Popen[bytes]"]:
    if sys.platform == "win32":
        pytest.skip("a program cannot be given another name here without everything beside it")
    if sys.platform == "darwin":
        # Python starts another program of its own there, which keeps its own name. This one says “y” as fast as it can.
        shutil.copy("/usr/bin/yes", tmp_path / "llama-server")
    else:
        (tmp_path / "llama-server").symlink_to(sys.executable)
    running = subprocess.Popen([str(tmp_path / "llama-server"), "-c", "while True: pass"], stdout=subprocess.DEVNULL)
    yield running
    running.kill()
    running.wait()


def test_a_real_engine_at_work_is_counted_and_nexus_is_one_line(engine: "subprocess.Popen[bytes]") -> None:
    measured = Machine()
    while psutil.Process(engine.pid).name() != "llama-server":
        time.sleep(0.01)
    measured.own()
    time.sleep(1)
    parts = {part.part: part for part in measured.own()}
    whole = 100 / (psutil.cpu_count() or 1)
    assert whole * 0.4 < parts["model"].cpu < whole * 1.2, "it keeps one thread of the processor busy"
    measured.processes()
    rows = [row for row in measured.processes(500, "memory") if row.own]
    assert [(row.name, row.count >= 2) for row in rows] == [("NEXUS", True)]


async def test_an_alarm_says_when_it_is_nexus_itself(nexus: Nexus, monkeypatch: pytest.MonkeyPatch) -> None:
    def busiest(name: str, cpu: float, own: bool) -> list[ProcessView]:
        return [ProcessView(pid=1, name=name, cpu=cpu, memory=9, memory_bytes=1, user="", started_at=0, own=own)]

    parts = [Part(part=part, cpu=cpu, memory_bytes=1, count=1) for part, cpu in (("service", 1), ("model", 74))]
    monkeypatch.setattr(nexus.monitor.machine, "own", lambda: parts)
    monkeypatch.setattr(nexus.monitor.machine, "processes", lambda *_: busiest("NEXUS", 75, True))
    await nexus.monitor._raise("cpu", 95)
    monkeypatch.setattr(nexus.monitor.machine, "processes", lambda *_: busiest("MsMpEng", 61, False))
    await nexus.monitor._raise("cpu", 96)
    said = [note["body"] for note in nexus.notifications.recent(2)]
    assert "MsMpEng uses 61%." in said
    assert "NEXUS itself uses 75%, most of it for the model that runs on this computer." in said


async def test_the_diagnosis_counts_all_of_nexus_and_names_who_keeps_the_computer_busy(
    nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    parts = [
        Part(part="service", cpu=0.5, memory_bytes=100, count=1),
        Part(part="model", cpu=40, memory_bytes=900, count=1),
    ]
    monkeypatch.setattr(nexus.monitor.machine, "own", lambda: parts)
    vitals = nexus.monitor.sample().model_copy(update={"cpu": 80.0})
    nexus.monitor.history.append(vitals)
    found = await diagnostics.report(nexus)
    assert (found["usage"]["nexus_cpu"], found["usage"]["nexus_memory"]) == (40.5, 1000)
    assert [part["part"] for part in found["usage"]["nexus"]] == ["service", "model"]
    assert found["usage"]["busiest"] and {"name", "cpu", "own"} == set(found["usage"]["busiest"][0])
    text = diagnostics.written(found, Path("no such log"))
    assert "NEXUS itself: processor 40.5%" in text and "model: processor 40.0%" in text and "busiest now: " in text
    assert "It writes with" not in text, "no model runs on this computer"
    found["brain"] |= {"threads": (6, 9), "speed": (16.04, 250.4)}
    text = diagnostics.written(found, Path("no such log"))
    assert "It writes with 6 threads of the processor and reads with 9." in text
    assert "it wrote 16.0 tokens a second, and read 250." in text
    nexus.monitor.history.append(vitals.model_copy(update={"cpu": 4.0}))
    assert (await diagnostics.report(nexus))["usage"]["busiest"] == [], "a computer at rest has nobody to name"


async def test_what_nexus_takes_can_be_asked_for(client: httpx.AsyncClient) -> None:
    found = (await client.get("/api/machine/nexus")).json()
    assert found[0]["part"] == "service" and found[0]["memory_bytes"] > 0
