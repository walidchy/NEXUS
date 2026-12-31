"""Services, projects, programs and the machine. Real programs wherever this computer has them."""

import asyncio
import contextlib
import json
import os
import shutil
import struct
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import pytest

from nexus.application.bus import Bus
from nexus.application.monitor import Alarm, Monitor
from nexus.bootstrap import Nexus
from nexus.domain.plan import PlanState, StepState
from nexus.infrastructure.detect import find_projects, git_state, read_project
from nexus.infrastructure.hosts import HostError, current_host
from nexus.infrastructure.machine import Machine, ProcessView, Vitals
from nexus.infrastructure.probes import probe_address, probe_service, wait_for
from nexus.infrastructure.supervisor import Supervisor
from tests.conftest import free_port

Handler = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


async def pretend(handler: Handler) -> AsyncIterator[int]:
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    async with server:
        yield server.sockets[0].getsockname()[1]


# -- who is on the port -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def postgres(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    """A real PostgreSQL server in a temporary folder."""
    found = shutil.which("pg_ctl") or next(
        (str(path) for path in Path("/usr/lib/postgresql").glob("*/bin/pg_ctl")), None
    )
    if not found or (hasattr(os, "geteuid") and os.geteuid() == 0 and not shutil.which("runuser")):
        pytest.skip("PostgreSQL is not installed here")
    folder, port = tmp_path_factory.mktemp("pg"), free_port()
    prefix = ["runuser", "-u", "postgres", "--"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []
    if prefix:
        for place in (folder, *folder.parents):
            if str(place).startswith("/tmp/") or "pytest" in str(place):
                place.chmod(0o755)
        shutil.chown(folder, "postgres")
    tools = Path(found).parent
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "check": True, "cwd": "/"}
    subprocess.run([*prefix, str(tools / "initdb"), "-D", str(folder / "data"), "-A", "trust", "-U", "test"], **quiet)
    options = f"-p {port} -k {folder} -c listen_addresses=127.0.0.1"
    subprocess.run([*prefix, found, "-D", str(folder / "data"), "-o", options, "-w", "start"], **quiet)
    yield port
    subprocess.run([*prefix, found, "-D", str(folder / "data"), "-m", "immediate", "stop"], **quiet)


async def test_a_real_postgresql(postgres: int) -> None:
    seen = await probe_service("postgresql", "PostgreSQL", postgres)
    assert (seen.ok, seen.detail) == (True, "speaks the PostgreSQL protocol")


async def test_a_real_redis() -> None:
    if not shutil.which("redis-server"):
        pytest.skip("Redis is not installed here")
    port = free_port()
    process = subprocess.Popen(
        ["redis-server", "--port", str(port), "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL
    )
    try:
        seen = await wait_for(lambda: probe_service("redis", "Redis", port), 5)
        assert (seen.ok, seen.detail) == (True, "answered PONG")
    finally:
        process.terminate()
        process.wait()


async def test_something_else_on_the_port_is_not_postgresql() -> None:
    async def web(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(8)
        writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        await writer.drain()
        writer.close()

    async for port in pretend(web):
        seen = await probe_service("postgresql", "PostgreSQL", port)
        assert not seen.ok
        assert seen.detail == "Something else is using this port"


async def test_mysql_and_mongodb_introduce_themselves() -> None:
    async def mysql(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        body = b"\x0a8.4.0\x00rest"
        writer.write(struct.pack("<I", len(body))[:3] + b"\0" + body)
        await writer.drain()

    async def mongo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        size = struct.unpack("<i", await reader.readexactly(4))[0]
        await reader.readexactly(size - 4)
        writer.write(struct.pack("<iiii", 16, 2, 1, 2013))
        await writer.drain()

    async for port in pretend(mysql):
        assert (await probe_service("mysql", "MySQL", port)).detail == "MySQL 8.4.0"
    async for port in pretend(mongo):
        assert (await probe_service("mongodb", "MongoDB", port)).ok


async def test_a_silent_port_does_not_hang() -> None:
    async def silent(reader: asyncio.StreamReader, _: asyncio.StreamWriter) -> None:
        await reader.read()

    async for port in pretend(silent):
        assert (await probe_service("redis", "Redis", port, limit=0.2)).detail == "No answer in time"


async def test_nothing_is_listening(port: int) -> None:
    assert (await probe_service("postgresql", "PostgreSQL", port)).detail == "Nothing is listening"
    assert not (await probe_address(f"http://127.0.0.1:{port}/", limit=1)).ok


async def test_checking_the_real_server_through_an_order(nexus: Nexus, drive, postgres: int) -> None:
    await drive(f"remember that postgres runs on port {postgres}")
    plan = await drive("is PostgreSQL running?")
    assert plan.reply == f"PostgreSQL answers on port {postgres}."
    assert plan.steps[0].evidence[0].detail == "speaks the PostgreSQL protocol"


async def test_a_service_that_does_not_start_is_not_called_started(
    nexus: Nexus, drive, host, port: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    await drive(f"remember that redis runs on port {port}")
    monkeypatch.setattr("nexus.tools.services.wait_for", lambda check, limit: wait_for(check, 0.1))
    plan = await drive("start redis")
    assert host.started == ["redis"]
    assert plan.steps[0].state is StepState.FAILED
    assert "does not answer" in plan.reply


# -- projects ---------------------------------------------------------------------------------


def write(folder: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return folder


VITE = json.dumps(
    {
        "scripts": {"dev": "vite --port 5199", "test": "vitest"},
        "dependencies": {"react": "19"},
        "devDependencies": {"vite": "7", "typescript": "5"},
    }
)


@pytest.mark.parametrize(
    ("files", "stack", "roles", "needs"),
    [
        ({"package.json": VITE}, ("React", "TypeScript"), {"frontend": 5199, "tests": None}, {}),
        ({"requirements.txt": "fastapi\nuvicorn", "app/main.py": "from fastapi import FastAPI\napp = FastAPI()", ".env": "DATABASE_URL=postgresql+asyncpg://u:p@localhost:5433/x"}, ("Python", "FastAPI"), {"backend": 8000}, {"postgresql": 5433}),
        ({"manage.py": "", "requirements.txt": "Django"}, ("Python", "Django"), {"backend": 8000}, {}),
        ({"composer.json": json.dumps({"require": {"laravel/framework": "^12"}}), "artisan": "", ".env.example": "DB_CONNECTION=pgsql\nDB_HOST=127.0.0.1\nDB_PORT=5434"}, ("Laravel", "PHP"), {"backend": 8000, "tests": None, "worker": None}, {"postgresql": 5434}),
        ({"backend/pom.xml": "<parent>spring-boot-starter-parent</parent>", "backend/src/main/resources/application.properties": "server.port=8181\nspring.datasource.url=jdbc:postgresql://localhost:5435/x", "frontend/package.json": VITE}, ("React", "TypeScript"), {"backend": 8181, "frontend": 5199}, {"postgresql": 5435}),
        ({"compose.yaml": "services:\n  db:\n    image: postgres:17\n    ports: ['${DB_PORT:-5436}:5432']\n  cache:\n    image: redis:7\n    ports: ['127.0.0.1:6390:6379']", "go.mod": "module x", "main.go": "package main"}, ("Go",), {"backend": None, "tests": None}, {"postgresql": 5436, "redis": 6390}),
    ],
    ids=["vite", "fastapi", "django", "laravel", "spring", "compose"],
)  # fmt: skip
def test_projects_are_recognised(
    tmp_path: Path, files: dict[str, str], stack: tuple[str, ...], roles: dict[str, int | None], needs: dict[str, int]
) -> None:
    project = read_project(write(tmp_path / "thing", files))
    assert set(stack) <= set(project.stack)
    found = {task.role: task.port for task in project.tasks}
    assert {role: found.get(role, "missing") for role in roles} == roles
    assert {need.service: need.port for need in project.needs} == needs


def test_passwords_in_settings_files_are_not_kept(tmp_path: Path) -> None:
    project = read_project(
        write(
            tmp_path / "x",
            {"requirements.txt": "flask", ".env": "DATABASE_URL=mysql://root:hunter2@localhost/x\nAPI_KEY=abc"},
        )
    )
    assert "hunter2" not in project.model_dump_json()
    assert "root" not in json.loads(project.model_dump_json())["needs"][0].values()


def test_a_broken_manifest_does_not_hide_the_project(tmp_path: Path) -> None:
    project = read_project(
        write(tmp_path / "x", {"package.json": "{broken", "requirements.txt": "flask", "app.py": ""})
    )
    assert project.task("backend") is not None


def test_dependencies_are_not_projects(tmp_path: Path) -> None:
    write(
        tmp_path,
        {
            "a/package.json": "{}",
            "a/node_modules/b/package.json": "{}",
            "c/d/pyproject.toml": "",
            ".hidden/package.json": "{}",
        },
    )
    assert [path.name for path in find_projects(tmp_path)] == ["a", "d"]


def test_the_name_comes_from_the_readme(tmp_path: Path) -> None:
    readme = "![logo](x.png)\n\n```sh\n# install\n```\n\n# Tea Shop — the best\n\nSells **tea** online. And cups.\n"
    project = read_project(write(tmp_path / "shop-v2", {"README.md": readme, "go.mod": ""}))
    assert (project.name, project.summary) == ("Tea Shop", "Sells tea online.")


def test_git_state(tmp_path: Path) -> None:
    write(tmp_path, {"a.txt": "1"})
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*git, "init", "-q", "-b", "work"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "First"], check=True)
    write(tmp_path, {"b.txt": "2"})
    state = git_state(tmp_path)
    assert (state["branch"], state["changes"], state["last_commit"]) == ("work", 1, "First")


def test_two_folders_with_one_name(nexus: Nexus, tmp_path: Path) -> None:
    write(tmp_path / "code", {"one/api/go.mod": "", "two/api/go.mod": ""})
    assert [project["id"] for project in nexus.scan(tmp_path / "code")] == ["api", "api-2"]
    assert [project["id"] for project in nexus.scan(tmp_path / "code")] == ["api", "api-2"]


def test_an_edited_command_survives_a_new_scan(nexus: Nexus, shop: str) -> None:
    before = nexus.projects.get(shop).task("backend").argv
    nexus.scan(Path(nexus.projects.get(shop).path).parent)
    assert nexus.projects.get(shop).task("backend").argv == before


# -- programs ---------------------------------------------------------------------------------


@pytest.fixture
async def supervisor() -> AsyncIterator[Supervisor]:
    found = Supervisor(Bus())
    yield found
    await found.stop_all()


async def test_children_end_with_their_parent(supervisor: Supervisor, tmp_path: Path) -> None:
    """Development servers start a second process that survives a careless stop."""
    import psutil

    script = "import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); print(p.pid, flush=True); time.sleep(60)"
    run = await supervisor.start("p", "backend", "p", (sys.executable, "-c", script), tmp_path)
    async with asyncio.timeout(10):
        while not run.log:
            await asyncio.sleep(0.02)
    child = int(run.log[0])
    assert psutil.pid_exists(child)
    await supervisor.stop(run)
    # It may end between two looks at it, and then there is nothing to ask for its state.
    with contextlib.suppress(psutil.NoSuchProcess):
        async with asyncio.timeout(5):
            while psutil.Process(child).status() != psutil.STATUS_ZOMBIE:
                await asyncio.sleep(0.05)
    assert not run.alive


async def test_a_program_does_not_see_the_token(
    supervisor: Supervisor, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NEXUS_TOKEN", "secret-token")
    run = await supervisor.start(
        "p", "backend", "p", (sys.executable, "-c", "import os; print(os.environ.get('NEXUS_TOKEN'))"), tmp_path
    )
    await run.process.wait()
    await run.reader
    assert list(run.log) == ["None"]


async def test_the_last_lines_of_a_quiet_program_arrive(supervisor: Supervisor, tmp_path: Path) -> None:
    async with supervisor._bus.subscribe() as queue:
        await supervisor.start(
            "p",
            "backend",
            "p",
            (sys.executable, "-c", "print('ready', flush=True); import time; time.sleep(30)"),
            tmp_path,
        )
        async with asyncio.timeout(10):
            while (event := await queue.get()).type != "run.output":
                continue
    assert event.data["lines"] == ["ready"]


async def test_a_missing_program_is_explained(supervisor: Supervisor, tmp_path: Path) -> None:
    with pytest.raises(HostError, match="did not start"):
        await supervisor.start("p", "backend", "p", ("no-such-program",), tmp_path)


async def test_a_taken_port_is_named_before_starting(nexus: Nexus, drive, shop: str) -> None:
    import socket

    port = nexus.projects.get(shop).task("backend").port
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", port))
        holder.listen()
        plan = await drive("start the backend of shop")
    assert plan.steps[-1].state is StepState.FAILED
    assert f"Port {port} is already used" in plan.steps[-1].error


async def test_running_tests_reports_their_result(nexus: Nexus, drive, shop: str) -> None:
    folder = nexus.projects.get(shop).path
    nexus.projects.edit_task(shop, "tests", [sys.executable, "-c", "print('3 passed')"], folder, None)
    assert (await drive("run the tests of shop")).steps[0].summary == "3 passed"
    nexus.projects.edit_task(
        shop, "tests", [sys.executable, "-c", "print('1 failed'); raise SystemExit(1)"], folder, None
    )
    failed = await drive("run the tests of shop")
    assert failed.state is PlanState.FAILED
    assert "1 failed" in failed.steps[0].error


# -- the machine ------------------------------------------------------------------------------


def vitals(**changes: object) -> Vitals:
    base = {
        "at": 0.0, "cpu": 20.0, "cores": [20.0, 20.0], "memory": 40.0, "memory_used": 4, "memory_total": 10, "swap": 0.0, "disk": 50.0,
        "disk_free": 100 * 10**9, "disk_total": 200 * 10**9, "sent": 0.0, "received": 0.0, "uptime": 60, "processes": 100,
    }  # fmt: skip
    return Vitals.model_validate({**base, **changes})


def process(name: str, cpu: float = 0, memory: float = 0) -> ProcessView:
    return ProcessView(
        pid=1, name=name, cpu=cpu, memory=memory, memory_bytes=int(memory * 10**8), user="me", started_at=0
    )


def test_real_readings_make_sense() -> None:
    machine = Machine()
    reading = machine.vitals()
    assert 0 <= reading.cpu <= 100
    assert 0 < reading.memory <= 100
    assert reading.uptime > 0
    # Whoever asks is NEXUS, and is listed under that name and not under the one of its program.
    assert [row.name for row in machine.processes(500, "memory") if row.own] == ["NEXUS"]


async def test_the_owner_of_a_port(nexus: Nexus, drive, shop: str) -> None:
    await drive("start the backend of shop")
    port = nexus.projects.get(shop).task("backend").port
    plan = await drive(f"which process is using port {port}?")
    assert plan.reply.startswith(f"Shop backend uses port {port}")
    free = await drive(f"which process is using port {free_port()}?")
    assert free.reply.startswith("Nothing uses port")


def test_an_alarm_waits_then_rings_once() -> None:
    alarm = Alarm(hold=60)
    assert alarm.update(True, False, 0) is None
    assert alarm.update(True, False, 59) is None
    assert alarm.update(True, False, 60) == "raised"
    assert alarm.update(True, False, 61) is None
    assert alarm.update(False, False, 70) is None  # just below the limit: still raised
    assert alarm.update(False, True, 80) == "cleared"


def test_a_short_peak_is_not_an_alarm() -> None:
    alarm = Alarm(hold=60)
    alarm.update(True, False, 0)
    alarm.update(False, False, 30)
    assert alarm.update(True, False, 65) is None


def test_what_slows_a_computer_down() -> None:
    top = [process("chrome", cpu=61, memory=30), process("java", cpu=5, memory=45)]
    causes = Monitor._causes(vitals(cpu=88, memory=93, swap=60), top)
    assert [cause["kind"] for cause in causes] == ["memory", "cpu", "swap"]
    assert "java" in causes[0]["text"]
    assert "chrome" in causes[1]["text"]
    assert Monitor._causes(vitals(), top) == []


async def test_why_is_my_computer_slow(nexus: Nexus, drive) -> None:
    plan = await drive("Why is my computer slow?")
    assert plan.state is PlanState.COMPLETED
    assert plan.steps[0].data["processes"]
    assert plan.reply


async def test_closing_a_program_always_asks(nexus: Nexus, drive, tmp_path: Path) -> None:
    if sys.platform == "win32":
        copy = tmp_path / "sleepyapp.exe"
        shutil.copy(Path(os.environ["SYSTEMROOT"]) / "System32" / "ping.exe", copy)
        program = subprocess.Popen([str(copy), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
    else:
        # Not Python under another name: on a Mac it starts a program of its own, which keeps its name.
        copy = tmp_path / "sleepyapp"
        shutil.copy(shutil.which("sleep") or "/bin/sleep", copy)
        program = subprocess.Popen([str(copy), "60"])
    try:
        assert nexus.operator.preview("kill sleepyapp").steps[0].risk.value == "destructive"
        plan = await drive("kill sleepyapp")
        assert plan.state is PlanState.COMPLETED, plan.steps[0].error
        assert program.poll() is not None
    finally:
        program.kill()


@pytest.mark.parametrize("name", ["systemd", "explorer", "csrss", "lsass"])
def test_the_system_is_never_closed(nexus: Nexus, name: str) -> None:
    assert nexus.operator.preview(f"kill {name}").steps[0].decision == "deny"


def test_this_system_lists_its_applications() -> None:
    assert isinstance(current_host().applications(), list)
