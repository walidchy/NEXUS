"""What the tests with real programs share: they move the real mouse and keyboard, so they run only where that is expected."""

import asyncio
import base64
import contextlib
import io
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import psutil
import pytest

from evals.task import Task
from nexus.bootstrap import Nexus
from nexus.domain.plan import Plan
from nexus.infrastructure.hands import current_hands
from nexus.providers.base import Turn
from nexus.security import Approval
from nexus.tools.pages import is_browser
from tests.fakes import Use

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
WANTED = bool(os.environ.get("NEXUS_DESKTOP_TESTS"))
on_a_desktop = pytest.mark.skipif(
    not WANTED or not (WINDOWS or MAC), reason="needs the desktop of Windows or of a Mac, and NEXUS_DESKTOP_TESTS=1"
)
on_windows = pytest.mark.skipif(not WANTED or not WINDOWS, reason="needs a Windows desktop and NEXUS_DESKTOP_TESTS=1")
on_a_mac = pytest.mark.skipif(not WANTED or not MAC, reason="needs the desktop of a Mac and NEXUS_DESKTOP_TESTS=1")

if MAC:
    EDGE = Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
    CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
else:
    EDGE = Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    CHROME = Path(os.environ.get("PROGRAMFILES", "")) / "Google" / "Chrome" / "Application" / "chrome.exe"


def ended(running: "subprocess.Popen[bytes]") -> None:
    """With everything that it has started."""
    with contextlib.suppress(psutil.Error):
        first = psutil.Process(running.pid)
        for one in [*first.children(recursive=True), first]:
            with contextlib.suppress(psutil.Error):
                one.kill()
    time.sleep(1)


@contextlib.contextmanager
def showing(program: list[str], folder: Path, form: str) -> Iterator[Path]:
    """One of the forms of `forms.cs` and `forms.py`. What is kept in it is written into this folder."""
    hands, until = current_hands(), time.monotonic() + 30
    before = {window.id for window in hands.windows()}
    running = subprocess.Popen([*program, str(folder), form])
    time.sleep(2)
    while {window.id for window in hands.windows()} <= before and time.monotonic() < until:
        time.sleep(0.2)  # the first start of a program that was built a moment ago takes its time
    try:
        yield folder
    finally:
        running.kill()


# -- browsers --------------------------------------------------------------------------------------


@contextlib.contextmanager
def started(browser: Path, folder: Path, *pages: Path) -> Iterator[None]:
    """A browser with a memory of its own, with these pages and with nothing of a first start."""
    quiet = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble")
    if MAC:  # it would ask for the keychain, which this computer has nobody to open for
        quiet = (*quiet, "--use-mock-keychain")
    running = subprocess.Popen(
        [str(browser), f"--user-data-dir={folder / 'profile'}", *quiet, *(page.as_uri() for page in pages)]
    )
    try:
        yield
    finally:
        ended(running)


@contextlib.contextmanager
def page_of(browser: Path, folder: Path, text: str, title: str) -> Iterator[None]:
    """One page, once its window is there."""
    (page := folder / "page.html").write_text(text, encoding="utf-8")
    with started(browser, folder, page):
        hands, until = current_hands(), time.monotonic() + 40
        while not any(window.title.startswith(title) for window in hands.windows()) and time.monotonic() < until:
            time.sleep(0.3)
        time.sleep(2)
        yield


@contextlib.contextmanager
def browsing(browser: Path, folder: Path, *titles: str) -> Iterator[None]:
    """A page for each title."""
    pages = []
    for at, title in enumerate(titles):
        (page := folder / f"{at}.html").write_text(f"<title>{title}</title><h1>{title}</h1>", encoding="utf-8")
        pages.append(page)
    with started(browser, folder, *pages):
        settled(len(titles), 40)
        yield


def tabs() -> list[str]:
    """What the tabs of the browsers are called, from left to right."""
    hands = current_hands()
    seen = [hands.controls(window.id) for window in hands.windows() if is_browser(window)]
    return [control.name for controls in seen for control in controls if control.role == "tab"]


def settled(count: int, patience: float = 8) -> list[str]:
    """The first words of the tabs, once there are so many. A tab is named for a moment longer than it is there, and is
    called like its file until its page has come."""
    until = time.monotonic() + patience
    while (len(seen := tabs()) != count or any(re.search(r"^Untitled$|\.html$", name) for name in seen)) and (
        time.monotonic() < until
    ):
        time.sleep(0.3)
    return [name.partition(" - ")[0] for name in seen]


def looked_at(title: str, patience: float = 10) -> str:
    """What the window in front is called, once it is this one: a browser that was just started may open another over it."""
    hands, until = current_hands(), time.monotonic() + patience
    while title not in hands.target().title and time.monotonic() < until:
        time.sleep(0.3)
    return hands.target().title


# -- NEXUS, and a model that is played --------------------------------------------------------------


async def carry_out(desk: Nexus, order: str) -> Plan:
    """One order, followed to its end, with a yes to whatever it asks."""
    reply = await desk.operator.submit(order)
    assert reply.plan is not None, reply.message["text"]
    plan = desk.runner.find(reply.plan["id"])
    assert plan is not None
    for _ in range(400):
        await asyncio.sleep(0.05)
        for step in plan.waiting:
            desk.runner.answer(plan.id, step.id, Approval(choice="once", fingerprint=step.fingerprint))
        if desk.runner.find(plan.id) is None:
            break
    await desk.operator.wait()
    return plan


def at_work_in(app: str) -> Task:
    asked = f"see to what is missing in the window of {app}"
    return Task(app, asked, "real", lambda world: True, approve=True, real=True)


def pressing(name: str, mark: str = "") -> Callable[[list[Turn]], list[Use]]:
    """A turn of the model: it presses what has this name, and this mark, in the list that it has just read."""

    def act(turns: list[Turn]) -> list[Use]:
        read = str(turns[-1]["content"])
        found = [line for line in read.splitlines() if f"“{name}”" in line and mark in line]
        assert found, f"“{name}” {mark} is not in:\n{read}"
        return [("window.press", {"what": found[0].split(".")[0]})]

    return act


def once_in_front(title: str, *uses: Use) -> Callable[[list[Turn]], list[Use]]:
    """A turn of the model, before which the user has brought this window to the front."""

    def act(turns: list[Turn]) -> list[Use]:
        hands = current_hands()
        hands.show(next(window.id for window in hands.windows() if window.title == title), "focus")
        return list(uses)

    return act


def pointing(colour: tuple[int, int, int], what: str, **how: str) -> Callable[[list[Turn]], list[Use]]:
    """A turn of a model that sees: it looks for this colour in the picture it was shown, and points at the middle of it."""

    def act(turns: list[Turn]) -> list[Use]:
        import numpy as np
        from PIL import Image

        shown = np.asarray(Image.open(io.BytesIO(base64.b64decode(turns[-1]["picture"]["data"]))).convert("RGB"))
        rows, columns = np.nonzero(np.abs(shown.astype(int) - colour).max(axis=2) < 40)
        assert len(rows) > 500, f"there is no {colour} in a picture of {shown.shape}"
        x, y = int(np.median(columns)), int(np.median(rows))
        return [("window.mouse", {"x": x, "y": y, "what": what, **how})]

    return act


def running(files: tuple[str, ...]) -> set[int]:
    """The processes with these names."""
    return {one.pid for one in psutil.process_iter(["name"]) if (one.info["name"] or "").casefold() in files}
