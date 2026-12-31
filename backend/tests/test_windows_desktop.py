"""NEXUS operating a real Windows program: finding its fields, typing, pressing and checking.

It moves the real mouse and keyboard, so it runs only where that is expected.
"""

import contextlib
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from evals.real import REAL, signed_in
from evals.run import one
from evals.task import Task
from evals.world import World
from nexus.bootstrap import Nexus, build
from nexus.domain.plan import PlanState, Risk, StepState
from nexus.infrastructure.hands import current_hands
from nexus.infrastructure.hosts.windows import WindowsHost
from nexus.providers.base import Turn
from nexus.tools.pages import is_browser
from tests.fakes import FakeHost, ScriptedModel, SeeingService, Use

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("NEXUS_DESKTOP_TESTS"),
    reason="needs a Windows desktop and NEXUS_DESKTOP_TESTS=1",
)


def test_windows_knows_where_the_desktop_is(tmp_path: Path) -> None:
    """With OneDrive it is not the folder of that name. The machines of GitHub have none, so only the question is tried."""
    asked, hands = (
        "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('MyDocuments')",
        current_hands(),
    )
    with signed_in():
        said = subprocess.run(
            ["powershell", "-NoProfile", "-Command", asked], capture_output=True, text=True, check=True
        )
        desktop, documents = (Path(line.strip()) for line in said.stdout.splitlines()[:2])
        home = Path(os.path.realpath(Path.home()))
        assert (hands.folder("Desktop", home), hands.folder("Documents", home)) == (desktop, documents)
        assert hands.folder("Music", home) is None
    assert hands.folder("Desktop", tmp_path) is None, "a pretend user has pretend folders"


FORMS = r"""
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
}
public class Preferences : Form {
  public Preferences(string folder) {
    Text = "Paper"; Width = 520; Height = 420; StartPosition = FormStartPosition.CenterScreen;
    var pages = new TabControl { Left = 10, Top = 10, Width = 480, Height = 300 };
    var general = new TabPage("General"); var writing = new TabPage("Writing");
    general.Controls.Add(new CheckBox { Text = "Open the last document at the start", Checked = true, Left = 20, Top = 20, Width = 300 });
    var spelling = new CheckBox { Text = "Check spelling while typing", Left = 20, Top = 20, Width = 300 };
    var language = new ComboBox { AccessibleName = "Language", DropDownStyle = ComboBoxStyle.DropDownList, Left = 20, Top = 60, Width = 200 };
    language.Items.AddRange(new object[] { "English", "French" }); language.SelectedIndex = 0;
    var notes = new TextBox { AccessibleName = "Notes", Multiline = true, Left = 20, Top = 100, Width = 400, Height = 120, Text = "first line" };
    writing.Controls.AddRange(new Control[] { spelling, language, notes });
    pages.TabPages.AddRange(new TabPage[] { general, writing });
    var ok = new Button { Text = "OK", Left = 300, Top = 330, Width = 80 };
    ok.Click += (s, e) => { File.WriteAllText(Path.Combine(folder, "options.txt"), spelling.Checked + "|" + language.Text + "|" + notes.Text); Close(); };
    Controls.AddRange(new Control[] { pages, ok });
  }
}
public class SignIn : Form {
  public SignIn(string folder) {
    Text = "Library"; Width = 420; Height = 260; StartPosition = FormStartPosition.CenterScreen;
    var card = new TextBox { AccessibleName = "Card number of the library", Left = 24, Top = 24, Width = 300 };
    var word = new TextBox { AccessibleName = "Password", PasswordChar = '*', Left = 24, Top = 60, Width = 300 };
    var go = new Button { Text = "Enter", Left = 24, Top = 100, Width = 100 };
    card.TextChanged += (s, e) => File.WriteAllText(Path.Combine(folder, "typed.txt"), card.Text);
    Controls.AddRange(new Control[] { card, word, go });
  }
}
public class Binder : Form {
  public Binder(string folder, string name) {
    Text = name + " - Binder"; Width = 420; Height = 240;
    var page = new TextBox { AccessibleName = "Page", Multiline = true, Left = 10, Top = 10, Width = 380, Height = 120 };
    page.TextChanged += (s, e) => File.WriteAllText(Path.Combine(folder, name + ".txt"), page.Text);
    var more = new Button { Text = "Details", Left = 10, Top = 150, Width = 100 };
    more.Click += (s, e) => new Details(folder).Show();  // nobody owns this window, so it is no dialog
    Controls.AddRange(new Control[] { page, more });
  }
}
public class Details : Form {
  public Details(string folder) {
    Text = "Details"; Width = 380; Height = 180;
    var title = new TextBox { AccessibleName = "Title", Left = 10, Top = 10, Width = 300 };
    var keep = new Button { Text = "Keep", Left = 10, Top = 60, Width = 100 };
    keep.Click += (s, e) => { File.WriteAllText(Path.Combine(folder, "details.txt"), title.Text); Close(); };
    Controls.AddRange(new Control[] { title, keep });
  }
}
public class Program {
  [STAThread] static void Main(string[] given) {
    if (given[1] == "binder") new Binder(given[0], "second").Show();
    Application.Run(
      given[1] == "registration" ? new Registration(given[0]) :
      given[1] == "preferences" ? new Preferences(given[0]) :
      given[1] == "binder" ? new Binder(given[0], "first") : (Form) new SignIn(given[0]));
  }
}
"""


@pytest.fixture(scope="module")
def program(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("program")
    (folder / "form.cs").write_text(FORMS)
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


@contextlib.contextmanager
def showing(program: Path, folder: Path, form: str) -> Iterator[Path]:
    running = subprocess.Popen([str(program), str(folder), form])
    time.sleep(2)
    try:
        yield folder
    finally:
        running.kill()


@pytest.fixture
def form(program: Path, tmp_path: Path) -> Iterator[Path]:
    with showing(program, tmp_path, "registration") as folder:
        yield folder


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


async def test_a_folder_comes_in_front_of_what_the_user_works_in(form: Path, desk: Nexus) -> None:
    """File Explorer runs already, and Windows kept the folder it was asked for behind every other window."""
    import asyncio

    hands, folder = desk.box.hands, form / "A folder to see"
    folder.mkdir()
    work = hands.target("Registration")
    subprocess.run([sys.executable, "-c", SOMEBODY, str(work.id)], check=True)
    assert hands.target().id == work.id
    await WindowsHost().open_path(folder)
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


async def test_a_window_that_has_no_answer_for_a_moment_is_asked_again(
    form: Path, desk: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While a page was being closed, Windows answered for a control that was gone with an error, and the order failed."""
    hands = desk.box.hands
    window, read, times = hands.target("Registration"), hands._controls, []  # type: ignore[attr-defined]

    def once_gone(of: int) -> object:
        times.append(of)
        if len(times) == 1:
            raise OSError(-2147220991, "An event was unable to invoke any of the subscribers")
        return read(of)

    monkeypatch.setattr(hands, "_controls", once_gone)
    assert "Full name" in {control.name for control in hands.controls(window.id)}
    assert len(times) == 2


def test_a_picture_of_a_window_is_taken_while_another_one_lies_over_it(program: Path, form: Path, desk: Nexus) -> None:
    """What is read from the screen is the window behind NEXUS, and not NEXUS."""
    hands = desk.box.hands
    window = hands.target("Registration")
    drawn = hands.picture(window.id)
    assert drawn is not None
    alone = drawn.points
    assert alone.shape[2] == 3 and alone.shape[0] > 50 and alone.std() > 0
    # Another window of the same size comes up in the same place.
    with showing(program, form, "binder"):
        import ctypes
        from ctypes import wintypes

        user32, place = ctypes.windll.user32, wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(window.id), ctypes.byref(place))
        over = [other for other in hands.windows() if "Binder" in other.title]
        assert over, [other.title for other in hands.windows()]
        for other in over:
            user32.SetWindowPos(wintypes.HWND(other.id), None, place.left, place.top, 0, 0, 0x0001)  # keeps its size
        time.sleep(0.5)
        assert hands.target().id != window.id
        covered = hands.picture(window.id)
    assert covered is not None and covered.points.shape == alone.shape
    assert (covered.points == alone).mean() > 0.98


# -- the pages of a real browser ------------------------------------------------------------------

EDGE = Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"


@contextlib.contextmanager
def browsing(folder: Path, *titles: str) -> Iterator[None]:
    """The browser of Windows with a page for each title, and with nothing of a first start."""
    pages = []
    for at, title in enumerate(titles):
        (page := folder / f"{at}.html").write_text(f"<title>{title}</title><h1>{title}</h1>", encoding="utf-8")
        pages.append(page.as_uri())
    quiet = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble")
    running = subprocess.Popen([str(EDGE), f"--user-data-dir={folder / 'profile'}", *quiet, *pages])
    try:
        settled(len(titles), 40)
        yield
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(running.pid)], capture_output=True, check=False)
        time.sleep(1)


def tabs() -> list[str]:
    """What the tabs of the browsers are called, from left to right."""
    hands = current_hands()
    seen = [hands.controls(window.id) for window in hands.windows() if is_browser(window)]
    return [control.name for controls in seen for control in controls if control.role == "tab"]


def settled(count: int, patience: float = 8) -> list[str]:
    """The first words of the tabs, once there are so many. A tab is named for a moment longer than it is there."""
    until = time.monotonic() + patience
    while (len(seen := tabs()) != count or "Untitled" in seen) and time.monotonic() < until:
        time.sleep(0.3)
    return [name.partition(" - ")[0] for name in seen]


@pytest.mark.skipif(not EDGE.is_file(), reason="needs Microsoft Edge")
async def test_one_page_of_a_real_browser_is_closed_and_the_others_stay(tmp_path: Path, desk: Nexus) -> None:
    with browsing(tmp_path, "News", "lofi - YouTube", "Notes"):
        assert settled(3) == ["News", "lofi", "Notes"]
        closed = await carry_out(desk, "close YouTube")
        assert closed.state is PlanState.COMPLETED, [step.error for step in closed.steps]  # type: ignore[attr-defined]
        assert settled(2) == ["News", "Notes"]
        closed = await carry_out(desk, "close this tab")
        assert closed.state is PlanState.COMPLETED, [step.error for step in closed.steps]  # type: ignore[attr-defined]
        assert len(settled(1)) == 1


@pytest.mark.skipif(not EDGE.is_file(), reason="needs Microsoft Edge")
async def test_the_search_bar_is_that_of_the_page_in_a_real_browser(tmp_path: Path, desk: Nexus) -> None:
    with browsing(tmp_path, "cats - YouTube"):
        hands = current_hands()
        assert settled(1) == ["cats"], [(window.app, window.title) for window in hands.windows()]
        assert is_browser(hands.target()), [(window.app, window.title) for window in hands.windows()]
        await carry_out(desk, "type lofi in the search bar")
    assert desk.box.host.opened == ["https://www.youtube.com/results?search_query=lofi"]  # type: ignore[attr-defined]


CHROME = Path(os.environ.get("PROGRAMFILES", "")) / "Google" / "Chrome" / "Application" / "chrome.exe"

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


@pytest.mark.parametrize("browser", [EDGE, CHROME], ids=["edge", "chrome"])
async def test_a_message_is_written_and_sent_on_a_page_of_a_real_browser(browser: Path, tmp_path: Path) -> None:
    """Full access in a site for messages: somebody is looked for and chosen, the message written, and Send asked."""
    if not browser.is_file():
        pytest.skip(f"needs {browser.name}")
    (page := tmp_path / "messages.html").write_text(CHAT, encoding="utf-8")
    quiet = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble")
    model = ScriptedModel(
        [("window.read", {"app": "Messages"})],
        [("window.write", {"field": "Search", "lines": ["salil"]})],
        pressing("Salil Al Majd", "button"),
        [("window.write", {"field": "Message", "lines": ["jarvis"]})],
        pressing("Send"),
        "Sent.",
    )
    running = subprocess.Popen([str(browser), f"--user-data-dir={tmp_path / 'profile'}", *quiet, page.as_uri()])
    try:
        hands = current_hands()
        until = time.monotonic() + 40
        while not any(window.title.startswith("Messages") for window in hands.windows()) and time.monotonic() < until:
            time.sleep(0.3)
        time.sleep(2)
        result = await one(at_work_in("Messages"), model, tmp_path / "eval")
        time.sleep(0.5)
        titles = [window.title for window in hands.windows()]
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(running.pid)], capture_output=True, check=False)
        time.sleep(1)
    read = model.results()
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 5, (result.detail, read)
    assert "“Sara Alami”" in read[0] and "“Sara Alami”" not in read[1], read[:2]  # the page heard the typing
    assert "Talking with Salil Al Majd" in read[2], read[2]
    assert any(title.startswith("Sent to Salil Al Majd: jarvis") for title in titles), (titles, read[-1])


# -- a page that says nothing of itself --------------------------------------------------------------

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
    pen.font = '34px "Segoe UI"';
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


def pointing(colour: tuple[int, int, int], what: str, **how: str) -> Callable[[list[Turn]], list[Use]]:
    """A turn of a model that sees: it looks for this colour in the picture it was shown, and points at the middle of it."""

    def act(turns: list[Turn]) -> list[Use]:
        import base64
        import io

        import numpy as np
        from PIL import Image

        shown = np.asarray(Image.open(io.BytesIO(base64.b64decode(turns[-1]["picture"]["data"]))).convert("RGB"))
        rows, columns = np.nonzero(np.abs(shown.astype(int) - colour).max(axis=2) < 40)
        assert len(rows) > 500, f"there is no {colour} in a picture of {shown.shape}"
        x, y = int(np.median(columns)), int(np.median(rows))
        return [("window.mouse", {"x": x, "y": y, "what": what, **how})]

    return act


@contextlib.contextmanager
def page_of(browser: Path, folder: Path, text: str, title: str) -> Iterator[None]:
    """One page in a window of this browser, with nothing of a first start."""
    (page := folder / "page.html").write_text(text, encoding="utf-8")
    quiet = ("--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble")
    running = subprocess.Popen([str(browser), f"--user-data-dir={folder / 'profile'}", *quiet, page.as_uri()])
    try:
        hands, until = current_hands(), time.monotonic() + 40
        while not any(window.title.startswith(title) for window in hands.windows()) and time.monotonic() < until:
            time.sleep(0.3)
        time.sleep(2)
        yield
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(running.pid)], capture_output=True, check=False)
        time.sleep(1)


@pytest.mark.parametrize("browser", [EDGE, CHROME], ids=["edge", "chrome"])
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


def test_a_picture_is_as_large_as_the_window_of_an_old_program(form: Path, desk: Nexus) -> None:
    """On a screen with larger letters Windows enlarges a program that knows nothing of them. What is written at the place
    of a button, in the picture, has to be its name all the same."""
    hands = desk.box.hands
    window = hands.target("Registration")
    hands.show(window.id, "focus")
    time.sleep(0.5)
    drawn = hands.picture(window.id)
    assert drawn is not None
    buttons = [one for one in hands.controls(window.id) if one.role == "button" and one.name in {"Keep", "Send"}]
    read = {one.name: desk.box.vision.words_at(drawn, one.center) for one in buttons}
    assert read == {"Keep": "Keep", "Send": "Send"}, (drawn.points.shape, drawn.frame, buttons)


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


# -- a model at work in a real window --------------------------------------------------------------


@pytest.mark.parametrize("task", REAL, ids=lambda task: task.id)
async def test_a_task_in_the_real_notepad(task: Task, tmp_path: Path) -> None:
    """The real list of programs, the real Notepad with its dialog for saving, and a model that is played."""
    result = await one(task, ScriptedModel(*task.solution), tmp_path)
    assert result.passed, f"{result.reply!r} {result.detail} {result.problem}"


def pressing(name: str, mark: str = "") -> Callable[[list[Turn]], list[Use]]:
    """A turn of the model: it presses what has this name, and this mark, in the list that it has just read."""

    def act(turns: list[Turn]) -> list[Use]:
        read = str(turns[-1]["content"])
        found = [line for line in read.splitlines() if f"“{name}”" in line and mark in line]
        assert found, f"“{name}” {mark} is not in:\n{read}"
        return [("window.press", {"what": found[0].split(".")[0]})]

    return act


def at_work_in(app: str) -> Task:
    asked = f"see to what is missing in the window of {app}"
    return Task(app, asked, "real", lambda world: True, approve=True, real=True)


async def test_an_option_on_the_second_page_of_a_real_window(program: Path, tmp_path: Path) -> None:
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
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 6, result.detail
    kept = (tmp_path / "options.txt").read_text(encoding="utf-8").splitlines()
    assert kept == ["True|French|first line", "second line, é à ç"]
    first, second, third, *_ = model.results()
    assert "box “Open the last document at the start” (on)" in first and "tab “General” (chosen)" in first
    assert "box “Check spelling while typing” (off)" in second and "choice “Language”: English (or French)" in second
    assert "box “Check spelling while typing” (on)" in third


def once_in_front(title: str, *uses: Use) -> Callable[[list[Turn]], list[Use]]:
    """A turn of the model, before which the user has brought this window to the front."""

    def act(turns: list[Turn]) -> list[Use]:
        hands = current_hands()
        hands.show(next(window.id for window in hands.windows() if window.title == title), "focus")
        return list(uses)

    return act


async def test_it_stays_in_its_window_when_another_one_of_the_program_comes_in_front(
    program: Path, tmp_path: Path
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
    program: Path, tmp_path: Path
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
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 4, result.detail
    assert (tmp_path / "details.txt").read_text() == "Plan"
    _, opened, _, kept = model.results()
    assert "“Details” has come up" in opened and "“Details” is closed" in kept


@pytest.mark.skipif(
    sys.platform != "win32" or sys.getwindowsversion().product_type != 1 or sys.getwindowsversion().build < 22000,
    reason="this Notepad comes with Windows 11",
)
async def test_a_setting_that_is_out_of_sight_in_the_notepad_of_windows_11(tmp_path: Path) -> None:
    """Its settings are longer than its window. What is further down is listed, and pressed without scrolling there."""
    model = ScriptedModel(
        [("app.open", {"app": "Notepad"})],
        [("window.read", {"app": "Notepad"})],
        pressing("Settings"),
        pressing("Spell check", "(on, further down)"),
        pressing("Spell check", "(off"),  # it has come into sight
        [("window.write", {"field": "Opening files", "lines": ["Open in a new window"]})],
        [("window.write", {"field": "Opening files", "lines": ["Open in a new tab"]})],
        "Everything is as it was.",
    )
    result = await one(at_work_in("Notepad"), model, tmp_path)
    assert [step.split(":")[1] for step in result.steps] == ["done"] * 7, result.detail
    seen = [read.partition("[checked: ")[2].partition("]")[0] for read in model.results()]
    assert seen[3:5] == ["“Spell check” is off now", "“Spell check” is on now"]
    assert "choice “Opening files”: Open in a new window" in model.results()[5]


async def test_nothing_is_typed_on_a_real_page_that_asks_for_a_password(program: Path, tmp_path: Path) -> None:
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
