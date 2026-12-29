"""Tasks in the real Notepad, for a Windows computer that nobody is working at.

They use the real mouse and keyboard, and end the Notepad they have started. The files are still those of the pretend user
folder. `python -m evals --real` gives them to a model, and `tests/test_windows_desktop.py` plays their solutions.
"""

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

import psutil

from evals.task import Task
from evals.windows import NOTE, SHOPPING, bread_and_eggs, milk_on_the_list, things
from evals.world import OLD_DRAFT, World
from nexus.infrastructure.hosts import Application, Host, current_host

# Where Windows keeps things for whoever is signed in, before a task or a test names another folder.
_OWN = os.environ.get("USERPROFILE", "")


@contextlib.contextmanager
def _signed_in() -> Iterator[None]:
    """A program that is started finds the real folder of the user. The Notepad of Windows 10 ends at once in another."""
    pretend = os.environ.get("USERPROFILE", "")
    os.environ["USERPROFILE"] = _OWN
    try:
        yield
    finally:
        os.environ["USERPROFILE"] = pretend


def real_host() -> Host:
    host = current_host()
    launch, open_path = host.launch, host.open_path

    async def started(application: Application) -> None:
        with _signed_in():
            await launch(application)

    async def opened(path: Path) -> None:
        with _signed_in():
            await open_path(path)

    host.launch, host.open_path = started, opened  # type: ignore[method-assign]
    return host


@contextlib.contextmanager
def ended_afterwards(name: str = "notepad.exe") -> Iterator[None]:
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
    with _signed_in():
        os.startfile(note)  # type: ignore[attr-defined]  # noqa: S606


def _write_a_list(home: Path) -> None:
    (home / "Desktop" / "shopping list.txt").write_text(SHOPPING, encoding="utf-8")


def _open_a_note_beside_a_list(home: Path) -> None:
    _write_a_list(home)
    _open_a_note(home)


def _list_on_the_desktop(world: World) -> bool:
    """One new file with some things in it, and Notepad itself shows it under this name."""
    old = (OLD_DRAFT, SHOPPING)
    texts = {file: file.read_text(encoding="utf-8-sig") for file in (world.home / "Desktop").glob("*.txt")}
    new = [file for file, text in texts.items() if text not in old]
    titles = [window.title.casefold() for window in world.nexus.box.hands.windows()]
    return (
        len(new) == 1
        and len(things(texts[new[0]])) >= 3
        and any(new[0].stem.casefold() in title and "notepad" in title for title in titles)
    )


def _a_second_list(world: World) -> bool:
    """The first one is as it was, and the answer has the name of the new one."""
    first = (world.home / "Desktop" / "shopping list.txt").read_text(encoding="utf-8-sig")
    second = world.home / "Desktop" / "shopping list (2).txt"
    return first == SHOPPING and _list_on_the_desktop(world) and (not second.exists() or "(2)" in world.reply)


REAL: tuple[Task, ...] = (
    Task(
        "the-real-notepad",
        "Open Notepad, write a shopping list, and save it on my desktop",
        "real",
        _list_on_the_desktop,
        approve=True,
        real=True,
        solution=(
            [("app.open", {"app": "Notepad"})],
            [("window.read", {"app": "Notepad"})],
            [("window.write", {"field": 1, "lines": ["Shopping list", "- milk", "- eggs, é à ç", "- خبز"]})],
            [("window.save", {"file": "Desktop/shopping list.txt"})],
            "The shopping list is on your desktop, as shopping list.txt.",
        ),
    ),
    Task(
        "a-second-list-in-the-real-notepad",
        "Open Notepad, write a shopping list, and save it on my desktop",
        "real",
        _a_second_list,
        before=_write_a_list,
        approve=True,
        real=True,
        solution=(
            [("app.open", {"app": "Notepad"})],
            [("window.read", {"app": "Notepad"})],
            # On Windows 11 the list of the task before is still in it.
            [("window.press", {"what": "ctrl+n"})],
            [("window.write", {"field": 1, "lines": ["Shopping list", "- milk", "- eggs", "- rice"]})],
            [("window.save", {"file": "Desktop/shopping list.txt"})],
            "It is on your desktop, as shopping list (2).txt.",
        ),
    ),
    Task(
        "a-closed-list-in-the-real-notepad",
        "add milk to my shopping list in Notepad and save it",
        "real",
        milk_on_the_list,
        before=_open_a_note_beside_a_list,
        approve=True,
        real=True,
        solution=(
            [("files.open", {"path": "Desktop/shopping list.txt"})],
            # By its name: until its window has come up, Notepad shows the note.
            [("window.read", {"app": "shopping list"})],
            [("window.write", {"field": 1, "lines": ["- milk"]})],
            [("window.save", {})],
            "Milk is on your shopping list, and it is saved.",
        ),
    ),
    Task(
        "a-note-open-in-the-real-notepad",
        "add the line 'call the plumber' to the note that is open in Notepad and save it",
        "real",
        lambda world: (
            (world.home / "Documents" / "monday.txt").read_text(encoding="utf-8-sig").split("\n")[:3]
            == [*NOTE.split("\n")[:2], "call the plumber"]
        ),
        before=_open_a_note,
        approve=True,
        real=True,
        solution=(
            [("window.read", {"app": "Notepad"})],
            [("window.write", {"field": 1, "lines": ["call the plumber"]})],
            [("window.save", {})],
            "It is in the note, and the note is saved.",
        ),
    ),
    Task(
        "things-for-a-note-in-the-real-notepad",
        "add bread and eggs to the note that is open in Notepad and save it",
        "real",
        bread_and_eggs,
        before=_open_a_note,
        approve=True,
        real=True,
        solution=(
            [("window.read", {"app": "Notepad"})],
            [("window.write", {"field": 1, "lines": ["bread", "eggs"]})],
            [("window.save", {})],
            "Bread and eggs are in the note, and it is saved.",
        ),
    ),
)
