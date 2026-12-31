"""Tasks in the real editor of the system, Notepad or TextEdit, for a computer that nobody is working at.

They use the real mouse and keyboard, and end the editor they have started. The files are still those of the pretend user
folder. `python -m evals --real` gives them to a model, and `tests/desktop` plays their solutions.
"""

import contextlib
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import psutil

from evals.task import Task
from evals.windows import NOTE, bread_and_eggs, things
from evals.world import World
from nexus.infrastructure.hosts import Application, Host, current_host

EDITOR, _PROCESS = ("TextEdit", "textedit") if sys.platform == "darwin" else ("Notepad", "notepad.exe")

# Where Windows keeps things for whoever is signed in, before a task or a test names another folder.
_OWN = os.environ.get("USERPROFILE", "")


@contextlib.contextmanager
def signed_in() -> Iterator[None]:
    """A program that is started finds the real folder of the user. The Notepad of Windows 10 ends at once in another."""
    pretend = os.environ.get("USERPROFILE", "")
    os.environ["USERPROFILE"] = _OWN
    try:
        yield
    finally:
        os.environ["USERPROFILE"] = pretend


def real_host() -> Host:
    host = current_host()
    launch = host.launch

    async def started(application: Application) -> None:
        with signed_in():
            await launch(application)

    host.launch = started  # type: ignore[method-assign]
    return host


@contextlib.contextmanager
def ended_afterwards(name: str = _PROCESS) -> Iterator[None]:
    """What of this program was not running before is ended, whatever is open in it."""
    before = _running(name)
    try:
        yield
    finally:
        for process in _running(name) - before:
            with contextlib.suppress(psutil.Error):
                process.kill()


def _running(name: str) -> set[psutil.Process]:
    return {process for process in psutil.process_iter(["name"]) if (process.info["name"] or "").casefold() == name}


def _open_a_note(home: Path) -> None:
    note = home / "Documents" / "monday.txt"
    note.write_text(NOTE, encoding="utf-8")
    if sys.platform == "win32":
        with signed_in():
            os.startfile(note)  # noqa: S606
    else:
        subprocess.run(["/usr/bin/open", "-a", EDITOR, str(note)], check=True, timeout=30)


def _written_in(file: Path) -> str:
    """The words of a file. TextEdit keeps how they look as well, whatever ending the file was given."""
    if file.suffix != ".rtf":
        return file.read_text(encoding="utf-8-sig")
    words = ["/usr/bin/textutil", "-convert", "txt", "-stdout", str(file)]
    return subprocess.run(words, capture_output=True, text=True, check=True, timeout=30).stdout


def _list_on_the_desktop(world: World) -> bool:
    """One new file with some things in it, and the editor itself shows it under this name."""
    desktop = world.home / "Desktop"
    new = [file for file in (*desktop.glob("*.txt"), *desktop.glob("*.rtf")) if file.name != "old-draft.txt"]
    titles = [
        window.title.casefold()
        for window in world.nexus.box.hands.windows()
        if window.app.casefold().removesuffix(".exe") == EDITOR.casefold()
    ]
    return (
        len(new) == 1
        and len(things(_written_in(new[0]))) >= 3
        and any(new[0].stem.casefold() in title for title in titles)
    )


REAL: tuple[Task, ...] = (
    Task(
        "the-real-notepad",
        f"Open {EDITOR}, write a shopping list, and save it on my desktop",
        "real",
        _list_on_the_desktop,
        approve=True,
        real=True,
        solution=(
            [("app.open", {"app": EDITOR})],
            [("window.read", {"app": EDITOR})],
            [("window.write", {"field": 1, "lines": ["Shopping list", "- milk", "- eggs, é à ç", "- خبز"]})],
            [("window.save", {"file": "Desktop/shopping list.txt"})],
            "The shopping list is on your desktop, as shopping list.txt.",
        ),
    ),
    Task(
        "a-note-open-in-the-real-notepad",
        f"add the line 'call the plumber' to the note that is open in {EDITOR} and save it",
        "real",
        lambda world: (
            (world.home / "Documents" / "monday.txt").read_text(encoding="utf-8-sig").split("\n")[:3]
            == [*NOTE.split("\n")[:2], "call the plumber"]
        ),
        before=_open_a_note,
        approve=True,
        real=True,
        solution=(
            [("window.read", {"app": EDITOR})],
            [("window.write", {"field": 1, "lines": ["call the plumber"]})],
            [("window.save", {})],
            "It is in the note, and the note is saved.",
        ),
    ),
    Task(
        "things-for-a-note-in-the-real-notepad",
        f"add bread and eggs to the note that is open in {EDITOR} and save it",
        "real",
        bread_and_eggs,
        before=_open_a_note,
        approve=True,
        real=True,
        solution=(
            [("window.read", {"app": EDITOR})],
            [("window.write", {"field": 1, "lines": ["bread", "eggs"]})],
            [("window.save", {})],
            "Bread and eggs are in the note, and it is saved.",
        ),
    ),
)
