"""The command line: run the service, give an order in a terminal, check an installation."""

import asyncio
import contextlib
import json
import logging
import logging.handlers
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path
from typing import IO, Annotated

import typer
from rich.console import Console
from rich.table import Table

from nexus import __version__
from nexus.security.redaction import redact

app = typer.Typer(
    help="NEXUS plans, asks, acts and verifies on this computer.",
    no_args_is_help=True,
    add_completion=False,
)
audit = typer.Typer(help="Read and check the audit log.", no_args_is_help=True)
app.add_typer(audit, name="audit")
console = Console()
Home = Annotated[Path | None, typer.Option("--home", help="Where NEXUS keeps its data.", envvar="NEXUS_HOME")]


class _Redacting(logging.Formatter):
    """Logs are often pasted into messages and issues, so secrets are removed on the way in."""

    def format(self, record: logging.LogRecord) -> str:
        return str(redact(super().format(record)))


def _logging(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        folder / "nexus.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(_Redacting("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for noisy in ("httpx", "httpcore", "alembic", "watchfiles", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _port(wanted: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    listener.bind(("127.0.0.1", wanted))
    return listener


ALREADY_RUNNING = "NEXUS is already running on this computer. Two of them would listen and speak at once."


def only_one(data: Path) -> IO[str] | None:
    """The one NEXUS that may run on a data folder holds this file. None means that another one does.

    The system lets go of it when the process ends, however it ends, so a crash leaves nothing behind.
    """
    data.mkdir(parents=True, exist_ok=True)
    held = (data / "nexus.lock").open("a+", encoding="utf-8")
    try:
        held.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        held.close()
        return None
    return held


def _interface() -> Path | None:
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return next(
        (folder for folder in (here / "interface", here / "desktop" / "dist") if (folder / "index.html").is_file()),
        None,
    )


@app.command()
def serve(
    home: Home = None,
    port: Annotated[int, typer.Option(help="0 picks a free port.")] = 0,
    with_window: Annotated[
        bool,
        typer.Option("--with-window", help="Started by the desktop window: ends when it closes.", hidden=True),
    ] = False,
    open_browser: Annotated[bool, typer.Option("--open", help="Open the interface in the browser.")] = False,
    dev: Annotated[bool, typer.Option(help="Also accept the interface from the Vite development server.")] = False,
) -> None:
    """Run the local service."""
    import uvicorn

    from nexus.api.app import create_app
    from nexus.bootstrap import build
    from nexus.settings import Paths

    token = os.environ.pop("NEXUS_TOKEN", "") or secrets.token_urlsafe(32)
    paths = Paths(home)
    held = only_one(paths.data)
    if held is None:
        # The window that started this process shows the sentence. A terminal prints it.
        if with_window:
            print(json.dumps({"refused": ALREADY_RUNNING}), flush=True)
        else:
            console.print(ALREADY_RUNNING)
        raise typer.Exit(3)
    _logging(paths.logs)
    nexus = build(home)
    listener = _port(port)
    chosen = listener.getsockname()[1]
    origins = frozenset({"http://localhost:1420", "http://127.0.0.1:1420"}) if dev else frozenset()
    interface = _interface()
    service = create_app(nexus, token, origins, interface)
    server = uvicorn.Server(
        uvicorn.Config(
            service,
            log_config=None,
            access_log=False,
            ws_max_size=1 << 20,
            timeout_graceful_shutdown=8,
        )
    )
    if with_window:
        # One line for the window that started this process. It ends the service by closing the pipe.
        print(json.dumps({"port": chosen, "version": __version__}), flush=True)
        nexus.shell.attach()
        threading.Thread(target=_until_closed, args=(server,), daemon=True).start()
    else:
        # The part after # stays in the browser. It is not sent to any server.
        address = f"http://127.0.0.1:{chosen}/#token={token}"
        console.print(f"NEXUS {__version__} is ready. Data: {paths.data}")
        console.print(f"Open {address}" if interface else f"Port {chosen}, token {token}", soft_wrap=True)
        if open_browser and interface:
            webbrowser.open(address)
    with held:
        asyncio.run(server.serve(sockets=[listener]))


def _until_closed(server: object) -> None:
    with contextlib.suppress(OSError, ValueError):
        while sys.stdin.readline():
            continue
    server.should_exit = True  # type: ignore[attr-defined]


@app.command("do")
def do(
    order: Annotated[list[str], typer.Argument(help="What you want, in English, French or Darija.")],
    home: Home = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Show the plan and stop.")] = False,
) -> None:
    """Give one order in the terminal. Steps that need permission ask here."""
    asyncio.run(_do(" ".join(order), home, dry_run))


async def _do(text: str, home: Path | None, dry_run: bool) -> None:
    from nexus.bootstrap import build
    from nexus.domain.plan import StepState
    from nexus.security import Approval

    nexus = build(home)
    nexus.refresh_applications()
    try:
        if dry_run:
            plan = nexus.operator.preview(text)
            table = Table("Step", "Touches", "Risk", "Decision", title=text)
            for step in plan.steps:
                table.add_row(step.title, step.scope_label, step.risk.value, f"{step.decision}: {step.reason}")
            console.print(table)
            for item in plan.unclear:
                console.print(f"Not clear: {item.source}")
            return
        async with nexus.bus.subscribe(watching=True) as queue:
            reply = await nexus.operator.submit(text)
            if reply.message["role"] == "nexus" and reply.message["text"]:
                console.print(reply.message["text"])
            waiting = asyncio.create_task(nexus.operator.wait())
            shown: dict[str, str] = {}
            while not (waiting.done() and queue.empty()):
                try:
                    async with asyncio.timeout(0.2):
                        event = await queue.get()
                except TimeoutError:
                    continue
                if (
                    event.type == "message.added"
                    and event.data["role"] == "nexus"
                    and event.data["id"] != reply.message["id"]
                ):
                    console.print(event.data["text"])
                if event.type != "plan.changed":
                    continue
                for step in event.data["steps"]:
                    if shown.get(step["id"]) == step["state"]:
                        continue
                    shown[step["id"]] = step["state"]
                    if step["state"] == StepState.WAITING:
                        console.print(f"[yellow]{step['title']}[/] ({step['scope_label']}) {step['reason']}")
                        choice = await asyncio.to_thread(typer.prompt, "Allow? once, hour, always, refuse", "refuse")
                        nexus.runner.answer(
                            event.data["id"],
                            step["id"],
                            Approval(
                                choice=choice if choice in {"once", "hour", "always"} else "refuse",
                                fingerprint=step["fingerprint"],
                            ),
                        )
                    elif step["state"] in {"done", "already", "failed", "refused", "blocked"}:
                        seen = (
                            "; ".join(item["label"] for item in step["evidence"])
                            or step["summary"]
                            or step["error"]
                            or ""
                        )
                        console.print(
                            f"[{'green' if step['state'] in {'done', 'already'} else 'red'}]{step['state']:8}[/] {step['title']}  {seen}"
                        )
    finally:
        await nexus.close()


@app.command()
def doctor(home: Home = None) -> None:
    """Check that everything NEXUS needs is in place."""
    from nexus.bootstrap import build

    nexus = build(home)
    verdict = nexus.audit.verify()
    voice = nexus.voice.status()
    editor = nexus.box.host.editor(nexus.settings.current.editor)
    rows = [
        ("Version", __version__, True),
        ("Data", str(nexus.paths.data), nexus.paths.data.is_dir()),
        (
            "Database",
            f"schema {nexus.database.revision()}",
            nexus.database.revision() == nexus.database.head(),
        ),
        (
            "Audit log",
            f"{verdict.entries} entries, {'intact' if verdict.intact else verdict.reason}",
            verdict.intact,
        ),
        (
            "Editor",
            editor[1] if editor else "none found, folders open in the file manager",
            editor is not None,
        ),
        ("Hearing", "installed" if voice["ears"] else "not installed", voice["ears"]),
        ("Speech", "installed" if voice["voice"] else "not installed", bool(voice["voice"])),
        (
            "Language model",
            nexus.mind.model.label if nexus.mind.model else "none, orders still work",
            nexus.mind.model is not None,
        ),
        ("Projects", str(len(nexus.projects.all())), True),
    ]
    table = Table("", "Check", "Result")
    for name, result, fine in rows:
        table.add_row("[green]ok[/]" if fine else "[yellow]--[/]", name, result)
    console.print(table)
    nexus.database.close()


@app.command()
def selftest() -> None:
    """Run the hands-free voice once on sound made here. Exits with 1 if NEXUS could not be called by voice."""
    from nexus.voice import selftest as voice

    checks = voice.run()
    table = Table("", "Part", "Result")
    for check in checks:
        mark = "[green]ok[/]" if check.fine else "[red]no[/]" if check.needed else "[yellow]--[/]"
        table.add_row(mark, check.name, check.detail)
    console.print(table)
    raise typer.Exit(0 if all(check.fine or not check.needed for check in checks) else 1)


@app.command()
def scan(folder: Path, home: Home = None) -> None:
    """Register the projects under a folder."""
    from nexus.bootstrap import build

    nexus = build(home)
    for project in nexus.scan(folder.expanduser().resolve()):
        parts = ", ".join(task["role"] for task in project["tasks"]) or "nothing to run"
        console.print(f"{project['name']}: {', '.join(project['stack']) or 'unknown stack'} ({parts})")
    nexus.database.close()


@audit.command("verify")
def verify(home: Home = None) -> None:
    """Recompute every digest. Exits with 1 if an entry was changed."""
    from nexus.bootstrap import build

    nexus = build(home)
    verdict = nexus.audit.verify()
    nexus.database.close()
    console.print(
        f"{verdict.entries} entries. "
        + ("The log is intact." if verdict.intact else f"Entry {verdict.broken_at}: {verdict.reason}")
    )
    raise typer.Exit(0 if verdict.intact else 1)


@audit.command("export")
def export(target: Path, home: Home = None) -> None:
    """Write the log as JSON lines."""
    from nexus.bootstrap import build

    nexus = build(home)
    with target.open("w", encoding="utf-8") as file:
        file.writelines(nexus.audit.export())
    nexus.database.close()
    console.print(f"Wrote {target}")


@app.command()
def report(
    home: Home = None,
    hours: Annotated[float, typer.Option(help="How far back to look. The recorder keeps seven days.")] = 168,
) -> None:
    """What the voice did: calls nobody followed up, time per stage, cost at rest, and this computer.

    It reads the flight recorder of the voice, `logs/voice.jsonl`. NEXUS does not have to run.
    """
    from datetime import UTC, datetime, timedelta

    from nexus.infrastructure import hardware
    from nexus.settings import Paths
    from nexus.voice import recorder
    from nexus.voice import report as voice_report

    lines = recorder.read(Paths(home).logs / "voice.jsonl", datetime.now(UTC) - timedelta(hours=hours))
    console.print(hardware.written(hardware.probe()), highlight=False)
    console.print()
    if not lines:
        console.print("The flight recorder of the voice is empty. It writes while the microphone is on.")
        raise typer.Exit(0)
    console.print(voice_report.written(voice_report.summary(lines), hardware.processes()), highlight=False)


@app.command()
def version() -> None:
    """Print the version."""
    console.print(__version__)
