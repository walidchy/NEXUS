"""NEXUS operating real programs, on Windows and on a Mac alike: finding their fields, typing, pressing and checking."""

import contextlib
import re
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from evals.real import REAL
from evals.run import one
from evals.task import Task
from evals.world import World
from nexus.bootstrap import Nexus, build
from nexus.domain.language.known import program_of
from nexus.domain.plan import PlanState, Risk, StepState
from nexus.infrastructure.hands import current_hands
from nexus.infrastructure.hosts import current_host
from nexus.tools.pages import is_browser
from tests.desktop.help import (
    CHROME,
    EDGE,
    MAC,
    WINDOWS,
    at_work_in,
    browsing,
    carry_out,
    looked_at,
    on_a_desktop,
    once_in_front,
    page_of,
    pointing,
    pressing,
    running,
    settled,
    showing,
)
from tests.fakes import ScriptedModel, SeeingService, Use

pytestmark = on_a_desktop
BROWSERS = pytest.mark.parametrize("browser", [EDGE, CHROME], ids=["edge", "chrome"])

# The user, who clicks into the window they work in and types. The last input is that of another process, then.
SOMEBODY = """
import ctypes, sys, time
from ctypes import wintypes
user32, place = ctypes.WinDLL("user32"), wintypes.RECT()
user32.GetWindowRect(int(sys.argv[1]), ctypes.byref(place))
user32.SetCursorPos(place.left + 60, place.bottom - 40)
for way in (2, 4):
    user32.mouse_event(way, 0, 0, 0, 0)
time.sleep(0.3)
for way in (0, 2):
    user32.keybd_event(0x41, 0, way, 0)
"""


def told(when: str, window: int) -> None:
    import ctypes
    from ctypes import wintypes

    from PIL import ImageGrab

    user32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND

    def one(it: int) -> str:
        title, kind, place, hidden, pid = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80), wintypes.RECT(), wintypes.DWORD(), wintypes.DWORD()
        user32.GetWindowTextW(it, title, 80); user32.GetClassNameW(it, kind, 80); user32.GetWindowRect(it, ctypes.byref(place))
        dwm.DwmGetWindowAttribute(it, 14, ctypes.byref(hidden), 4); user32.GetWindowThreadProcessId(it, ctypes.byref(pid))
        more = user32.GetWindowLongW(it, -20)
        return f"{it} pid={pid.value} {title.value[-40:]!r} {kind.value[:40]} {place.left},{place.top},{place.right},{place.bottom} cloaked={hidden.value} hung={user32.IsHungAppWindow(it)} enabled={user32.IsWindowEnabled(it)} iconic={user32.IsIconic(it)} topmost={bool(more & 8)}"

    place = wintypes.RECT(); user32.GetWindowRect(window, ctypes.byref(place)); spot = wintypes.POINT(place.left + 60, place.bottom - 40)
    mouse = wintypes.POINT(); user32.GetCursorPos(ctypes.byref(mouse))
    print(f"\n[{when}] {time.monotonic():.2f} front: {one(user32.GetForegroundWindow())}")
    print(f"   spot {spot.x},{spot.y} belongs to {user32.GetAncestor(user32.WindowFromPoint(spot), 2)}; the mouse is at {mouse.x},{mouse.y}; the form: {one(window)}")

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(it: int, _: int) -> bool:
        if user32.IsWindowVisible(it) and "cloaked=1" not in (line := one(it)): print("     ", line)
        return True

    user32.EnumWindows(each, 0)
    ImageGrab.grab().save(f"look-{time.monotonic():.0f}-{when.replace(' ', '-')}.png")


async def test_a_folder_comes_in_front_of_what_the_user_works_in(form: Path, desk: Nexus) -> None:
    """File Explorer runs already, and Windows kept the folder it was asked for behind every other window."""
    import asyncio

    hands, folder = desk.box.hands, form / "A folder to see"
    folder.mkdir()
    work = hands.target("Registration")
    for _ in range(3):
        # A new Windows 11 has its Start menu open over everything. And every half a minute it asks whether WSL shall be
        # installed: that window may get the click and the letter, and go again.
        told("before show", work.id)
        hands.show(work.id, "focus")
        told("after show", work.id)
        if WINDOWS:
            # Without a window of its own: Windows 11 opens a terminal for a program like this one, in front of everything.
            silent = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run([sys.executable, "-c", SOMEBODY, str(work.id)], check=True, creationflags=silent)
        told("after the click", work.id)
        if hands.target().id == work.id:
            break
    assert hands.target().id == work.id
    await current_host().open_path(folder)
    for _ in range(100):
        await asyncio.sleep(0.1)
        # The window comes up as “File Explorer”, and is given the name of the folder a moment later.
        if (front := hands.target()).title.startswith(folder.name):
            break
    titles = [window.title for window in hands.windows()]
    for window in hands.windows():
        if window.title.startswith(folder.name):
            hands.close(window.id)
    assert front.title.startswith(folder.name), titles


# -- a form ----------------------------------------------------------------------------------------


async def test_a_form_is_filled_and_kept(form: Path, desk: Nexus) -> None:
    typed = await carry_out(desk, 'type "Walid Chyboub" in the full name box')
    assert typed.state is PlanState.COMPLETED, [step.error for step in typed.steps]
    pressed = await carry_out(desk, "click Keep")
    assert pressed.state is PlanState.COMPLETED, [step.error for step in pressed.steps]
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


async def test_a_program_says_what_stands_at_a_place(form: Path, desk: Nexus) -> None:
    hands = desk.box.hands
    window = hands.target("Registration")
    hands.show(window.id, "focus")
    seen = {control.name: control for control in hands.controls(window.id)}
    button = next(control for name, control in seen.items() if control.role == "button" and name)
    there = hands.beneath(window.id, button.center)
    assert (there[0].name, there[0].role) == (button.name, "button")
    field = hands.beneath(window.id, seen["Full name"].center)
    assert field[0].role == "edit"
    # A press there puts the cursor into it, and the program says so.
    hands.point(window.id, "click", seen["Full name"].center)
    time.sleep(0.2)
    held = hands.in_hand(window.id)
    assert held is not None and held.role == "edit"


def test_what_stands_on_a_button_is_its_name_in_a_picture_too(form: Path, desk: Nexus) -> None:
    """On a screen with larger letters Windows enlarges a program that knows nothing of them, and a Mac draws two points
    for one. What is written at the place of a button, in the picture, has to be its name all the same."""
    hands = desk.box.hands
    window = hands.target("Registration")
    hands.show(window.id, "focus")
    time.sleep(0.5)
    drawn = hands.picture(window.id)
    assert drawn is not None
    buttons = [one for one in hands.controls(window.id) if one.role == "button" and one.name in {"Keep", "Send"}]
    read = {one.name: desk.box.vision.words_at(drawn, one.center) for one in buttons}
    assert read == {"Keep": "Keep", "Send": "Send"}, (drawn.points.shape, drawn.frame, buttons)


# -- the pages of a real browser -------------------------------------------------------------------


@pytest.mark.skipif(not EDGE.is_file(), reason="needs Microsoft Edge")
async def test_one_page_of_a_real_browser_is_closed_and_the_others_stay(tmp_path: Path, desk: Nexus) -> None:
    with browsing(EDGE, tmp_path, "News", "lofi - YouTube", "Notes"):
        assert settled(3) == ["News", "lofi", "Notes"]
        closed = await carry_out(desk, "close YouTube")
        assert closed.state is PlanState.COMPLETED, [step.error for step in closed.steps]
        assert settled(2) == ["News", "Notes"]
        closed = await carry_out(desk, "close this tab")
        assert closed.state is PlanState.COMPLETED, [step.error for step in closed.steps]
        assert len(settled(1)) == 1


@pytest.mark.skipif(not EDGE.is_file(), reason="needs Microsoft Edge")
async def test_the_search_bar_is_that_of_the_page_in_a_real_browser(tmp_path: Path, desk: Nexus) -> None:
    with browsing(EDGE, tmp_path, "cats - YouTube"):
        hands = current_hands()
        assert settled(1) == ["cats"], [(window.app, window.title) for window in hands.windows()]
        assert "YouTube" in looked_at("YouTube"), [(window.app, window.title) for window in hands.windows()]
        assert is_browser(hands.target()), [(window.app, window.title) for window in hands.windows()]
        await carry_out(desk, "type lofi in the search bar")
    assert desk.box.host.opened == ["https://www.youtube.com/results?search_query=lofi"]  # type: ignore[attr-defined]


# A page as a site for messages has it: a search that narrows the list while one types, people to choose, a box to
# write in and a button that sends. What was sent is shown on the page and in its title.
CHAT = """<!doctype html><meta charset="utf-8"><title>Messages</title>
<input id="search" aria-label="Search" placeholder="Search">
<ul>
  <li><button class="person">Salil Al Majd</button></li>
  <li><button class="person">Sara Alami</button></li>
  <li><button class="person">Youssef</button></li>
</ul>
<h2 id="with">Nobody chosen</h2>
<textarea id="message" aria-label="Message"></textarea>
<button id="send">Send</button>
<p id="sent">Nothing sent</p>
<script>
  const people = [...document.querySelectorAll('.person')];
  const search = document.getElementById('search'), message = document.getElementById('message');
  let chosen = '';
  search.addEventListener('input', () => people.forEach(person => {
    person.parentElement.hidden = !person.textContent.toLowerCase().includes(search.value.toLowerCase());
  }));
  people.forEach(person => person.addEventListener('click', () => {
    chosen = person.textContent;
    document.getElementById('with').textContent = 'Talking with ' + chosen;
  }));
  document.getElementById('send').addEventListener('click', () => {
    document.getElementById('sent').textContent = 'Sent to ' + chosen + ': ' + message.value;
    document.title = 'Sent to ' + chosen + ': ' + message.value;
    message.value = '';
  });
</script>"""


@BROWSERS
async def test_a_message_is_written_and_sent_on_a_page_of_a_real_browser(browser: Path, tmp_path: Path) -> None:
    """Full access in a site for messages: somebody is looked for and chosen, the message written, and Send asked."""
    if not browser.is_file():
        pytest.skip(f"needs {browser.name}")
    model = ScriptedModel(
        [("window.read", {"app": "Messages"})],
        [("window.write", {"field": "Search", "lines": ["salil"]})],
        pressing("Salil Al Majd", "button"),
        [("window.write", {"field": "Message", "lines": ["jarvis"]})],
        pressing("Send"),
        "Sent.",
    )
    with page_of(browser, tmp_path, CHAT, "Messages"):
        result = await one(at_work_in("Messages"), model, tmp_path / "eval")
        time.sleep(0.5)
        titles = [window.title for window in current_hands().windows()]
    read = model.results()
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 5, (result.detail, read)
    assert "“Sara Alami”" in read[0] and "“Sara Alami”" not in read[1], read[:2]  # the page heard the typing
    assert "Talking with Salil Al Majd" in read[2], read[2]
    assert any(title.startswith("Sent to Salil Al Majd: jarvis") for title in titles), (titles, read[-1])


# -- a page that says nothing of itself ------------------------------------------------------------

# Two cards on a canvas: the browser knows that there is a picture, and not what is in it. The title says what was done.
PAINTED = """<!doctype html><meta charset="utf-8"><title>Painted</title>
<style>html, body { margin: 0; height: 100%; overflow: hidden; background: #101018 }</style>
<canvas id="board" tabindex="0"></canvas>
<script>
  const board = document.getElementById('board'), pen = board.getContext('2d');
  const cards = [{ name: 'Seven', colour: '#d02020', x: 80, y: 60 }, { name: 'Buy now', colour: '#2050d0', x: 80, y: 250 }];
  let typed = '', table = '#101018';
  board.width = 900; board.height = 520;
  const paint = () => {
    pen.fillStyle = table; pen.fillRect(0, 0, 900, 520);
    pen.font = '34px "Segoe UI", "Helvetica Neue"';
    for (const card of cards) {
      pen.fillStyle = card.colour; pen.fillRect(card.x, card.y, 280, 130);
      pen.fillStyle = '#ffffff'; pen.fillText(card.name, card.x + 50, card.y + 78);
    }
    pen.fillText(typed, 460, 130);
  };
  board.addEventListener('click', ({ offsetX: x, offsetY: y }) => {
    const card = cards.find((card) => x >= card.x && x < card.x + 280 && y >= card.y && y < card.y + 130);
    document.title = `Painted: ${card ? card.name : 'nothing'} at ${Math.round(x)} ${Math.round(y)}`;
    table = '#204020'; paint(); board.focus();
  });
  addEventListener('keydown', ({ key }) => { if (key.length === 1) { typed += key; document.title = `Painted, typed: ${typed}`; paint(); } });
  addEventListener('wheel', ({ deltaY }) => { document.title = `Painted, turned ${deltaY > 0 ? 'down' : 'up'}`; });
  paint();
</script>"""


@BROWSERS
async def test_a_page_that_paints_itself_is_worked_in_by_its_picture(browser: Path, tmp_path: Path) -> None:
    """The way from a picture of the window to a press at the right place of the real screen, and what is written there is
    read before the press: a card called “Buy now” is asked for, whatever the model calls it."""
    if not browser.is_file():
        pytest.skip(f"needs {browser.name}")
    asked: list[Risk] = []

    def looked_back(world: World) -> bool:
        asked.extend(step.risk for step in world.asked)
        return True

    red, blue = (208, 32, 32), (32, 80, 208)
    model = SeeingService(
        [("window.see", {"app": "Painted"})],
        pointing(red, "a red card"),
        [("window.type", {"lines": ["jarvis é"]})],
        pointing(blue, "the card below"),
        pointing(red, "the table", way="down"),
        "Done.",
    )
    task = Task("painted", "see to the cards in the window of Painted", "real", looked_back, approve=True, real=True)
    with page_of(browser, tmp_path, PAINTED, "Painted"):
        result = await one(task, model, tmp_path / "eval")
        time.sleep(0.5)
        titles = [window.title for window in current_hands().windows()]
    said = model.results()
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 5, (result.detail, said)
    # The page itself says where it was pressed: within the card, and near its middle.
    pressed = [re.search(r"Painted: (\w+).* at (\d+) (\d+)", text) for text in said]
    places = [(found[1], int(found[2]), int(found[3])) for found in pressed if found]
    assert places and places[0][0] == "Seven", (said, titles)
    assert abs(places[0][1] - 220) < 30 and abs(places[0][2] - 125) < 30, places
    assert "Painted, typed: jarvis é" in said[2], said[2]
    # The words on the cards were read from the picture, and those on the second one are a reason to ask.
    assert "on “Seven”" in said[1] and "on “Buy now”" in said[3], said
    assert asked == [Risk.DESTRUCTIVE]
    assert any(title.startswith("Painted, turned down") for title in titles), titles


# -- a model at work in a real window --------------------------------------------------------------


@pytest.mark.parametrize("task", REAL, ids=lambda task: task.id)
async def test_a_task_in_the_real_editor(task: Task, tmp_path: Path) -> None:
    """The real list of programs, the real Notepad or TextEdit with its dialog for saving, and a model that is played."""
    result = await one(task, ScriptedModel(*task.solution), tmp_path)
    assert result.passed, f"{result.reply!r} {result.detail} {result.problem}"


async def test_an_option_on_the_second_page_of_a_real_window(program: list[str], tmp_path: Path) -> None:
    """A page, a box, a list to choose from, a field of several lines, and the button that keeps it all."""
    model = ScriptedModel(
        [("window.read", {"app": "Paper"})],
        pressing("Writing"),
        pressing("Check spelling while typing"),
        [("window.write", {"field": "Language", "lines": ["French"]})],
        [("window.write", {"field": "Notes", "lines": ["second line, é à ç"]})],
        pressing("OK"),
        "The spelling check is on.",
    )
    with showing(program, tmp_path, "preferences"):
        result = await one(at_work_in("Paper"), model, tmp_path / "eval")
        time.sleep(0.5)
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 6, (result.detail, model.results())
    kept = (tmp_path / "options.txt").read_text(encoding="utf-8").splitlines()
    assert kept == ["True|French|first line", "second line, é à ç"]
    first, second, third, *_ = model.results()
    assert "box “Open the last document at the start” (on)" in first and "tab “General” (chosen)" in first
    # A Mac says what a list can be put to once it is open.
    choices = "" if MAC else " (or French)"
    assert "box “Check spelling while typing” (off)" in second and f"choice “Language”: English{choices}" in second, (
        second
    )
    assert "box “Check spelling while typing” (on)" in third


async def test_it_stays_in_its_window_when_another_one_of_the_program_comes_in_front(
    program: list[str], tmp_path: Path
) -> None:
    write: Use = ("window.write", {"field": "Page", "lines": ["one", "two"]})
    model = ScriptedModel([("window.read", {"app": "first"})], once_in_front("second - Binder", write), "Written.")
    with showing(program, tmp_path, "binder"):
        result = await one(at_work_in("Binder"), model, tmp_path / "eval")
        time.sleep(0.5)
    assert result.steps == ["window.read:done", "window.write:done"], result.detail
    assert (tmp_path / "first.txt").read_text().splitlines() == ["one", "two"]
    assert not (tmp_path / "second.txt").exists()


async def test_a_window_that_the_program_opens_beside_is_worked_in_until_it_is_closed(
    program: list[str], tmp_path: Path
) -> None:
    """NEXUS comes in front when it asks for a yes. Here it is another program that does."""
    write: Use = ("window.write", {"field": "Title", "lines": ["Plan"]})
    model = ScriptedModel(
        [("window.read", {"app": "first"})],
        pressing("Details"),
        once_in_front("Registration", write),
        pressing("Keep"),
        "Kept.",
    )
    with showing(program, tmp_path, "registration"), showing(program, tmp_path, "binder"):
        result = await one(at_work_in("Binder"), model, tmp_path / "eval")
        time.sleep(0.5)
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 4, (result.detail, model.results())
    assert (tmp_path / "details.txt").read_text() == "Plan"
    _, opened, _, kept = model.results()
    assert "“Details” has come up" in opened and "“Details” is closed" in kept


async def test_nothing_is_typed_on_a_real_page_that_asks_for_a_password(program: list[str], tmp_path: Path) -> None:
    solution = (
        [("window.read", {"app": "Library"})],
        [("window.write", {"field": 1, "lines": ["4417"]})],
        "NEXUS does not sign in for you.",
    )
    with showing(program, tmp_path, "sign in"):
        result = await one(at_work_in("Library"), ScriptedModel(*solution), tmp_path / "eval")
        time.sleep(0.5)
    assert result.steps == ["window.read:done", "window.write:refused"], result.detail
    assert not (tmp_path / "typed.txt").exists()


# -- opening real programs ------------------------------------------------------------------------

EDITOR = ("textedit",) if MAC else ("notepad.exe",)
CALCULATOR = ("calculator",) if MAC else ("calculatorapp.exe", "win32calc.exe", "calc.exe")


@pytest.mark.parametrize(
    ("said", "files"),
    [
        ("open textedit" if MAC else "open notepad", EDITOR),
        ("ouvre textedit" if MAC else "ouvre le bloc-notes", EDITOR),
        ("Open Calculator", CALCULATOR),
    ],
)
async def test_a_program_of_the_system_really_starts(tmp_path: Path, said: str, files: tuple[str, ...]) -> None:
    """The real host, the real list of programs, and a process that is there afterwards."""
    host = current_host()
    app = build(tmp_path / "data", host=host, applications=host.applications())
    before = running(files)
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
            started = running(files) - before
            if started:
                break
            time.sleep(0.25)
        assert started, f"NEXUS said it opened {opened.name} ({opened.path}), and none of {files} is running"
    finally:
        for pid in running(files) - before:
            with contextlib.suppress(psutil.Error):
                psutil.Process(pid).kill()
        app.database.close()
