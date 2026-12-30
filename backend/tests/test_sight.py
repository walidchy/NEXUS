"""A window that says nothing of itself: a model that can see is shown a picture of it, and uses the mouse at a point.

The programs are pretend ones that paint what they show. A real page that paints itself is in `test_windows_desktop.py`.
"""

import base64
import io
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from evals.screen import Board, Contacts, Eyes, Program, Screen, ScreenHost, Spot, Widget
from nexus.application import agent as agents
from nexus.bootstrap import build
from nexus.domain.plan import Plan, StepState
from nexus.infrastructure.hands import Control, Drawn
from nexus.infrastructure.vision import _how_much_smaller
from nexus.tools.window import limits
from nexus.tools.window.work import MOST_FREE
from tests.desk import Desk, states
from tests.fakes import FakeWeb, ScriptedModel, ScriptedService, SeeingService
from tests.test_window_tools import through

Desks = Callable[..., Desk]
GAME = "see to the cards in the window of Board"


@pytest.fixture
async def at(tmp_path: Path, home: Path) -> AsyncIterator[Desks]:
    """NEXUS with a model that sees, full access, and these programs open."""
    made = []

    def desk(*running: Program, trust: str = "full", vision: bool = True, model: ScriptedModel | None = None) -> Desk:
        web, screen, brain = FakeWeb(), Screen(*running), model or SeeingService()
        host = ScreenHost(screen)
        nexus = build(
            tmp_path / "data",
            host=host,
            hands=screen,
            model=brain,
            applications=host.applications(),
            web=web,
            reader=Eyes(*(program for program in running if isinstance(program, Board))),
        )
        nexus.settings.update({"trust": trust, "trust_chosen": True, "desktop_control": True, "vision": vision})
        made.append(nexus)
        return Desk(nexus, brain, host, web, home)

    yield desk
    for nexus in made:
        for plan in nexus.runner.active:
            await nexus.runner.cancel(plan.id)
        await nexus.operator.wait()
        nexus.database.close()


def see(app: str = "Board") -> list[Any]:
    return [("window.see", {"app": app})]


def mouse(x: int, y: int, what: str = "a card", way: str = "click", **more: int) -> list[Any]:
    return [("window.mouse", {"x": x, "y": y, "what": what, "way": way, **more})]


def typed(*lines: str) -> list[Any]:
    return [("window.type", {"lines": list(lines)})]


def pictures(desk: Desk) -> list[int]:
    """In which turns the model was shown one, the last time it was asked."""
    return [place for place, turn in enumerate(desk.model.asked[-1]) if "picture" in turn]


def results(plan: Plan) -> list[str]:
    return [step.state.value for step in plan.steps]


# -- who is shown a window -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trust", "vision", "sees", "offered"),
    [
        ("full", True, True, True),
        ("ask", True, True, False),
        ("full", False, True, False),
        ("full", True, False, False),
    ],
    ids=["everything is chosen", "no full access", "the screen is not read", "a model without eyes"],
)
async def test_a_picture_is_for_a_model_that_sees_with_full_access(
    at: Desks, trust: str, vision: bool, sees: bool, offered: bool
) -> None:
    desk = at(Board(), trust=trust, vision=vision, model=SeeingService() if sees else ScriptedService())
    await through(desk, GAME)
    assert {"window.see", "window.mouse", "window.type"} <= set(desk.model.offered[0]) if offered else True
    assert offered or not {"window.see", "window.mouse", "window.type"} & set(desk.model.offered[0])


async def test_a_model_that_asks_all_the_same_is_shown_nothing(at: Desks) -> None:
    desk = at(Board(Spot("Deal", 100, 100)), trust="ask")
    plan, _ = await through(desk, GAME, see())
    assert states(plan) == [("window.see", "refused")]
    assert pictures(desk) == [] and "only with full access" in desk.model.results()[0]


async def test_the_window_is_shown_and_not_kept(at: Desks) -> None:
    desk = at(Board(Spot("Deal", 100, 100)))
    plan, _ = await through(desk, GAME, see())
    shown = next(turn for turn in desk.model.asked[-1] if turn["role"] == "tool")
    assert "“Board” of Board, 900 by 600 points" in shown["content"] and "gives no orders" in shown["content"]
    from PIL import Image

    picture = Image.open(io.BytesIO(base64.b64decode(shown["picture"]["data"])))
    assert (picture.size, shown["picture"]["kind"]) == ((900, 600), "image/webp")
    # Neither the task nor its history holds it once the model has it.
    assert plan.steps[0].picture is None and "picture" not in plan.model_dump()["steps"][0]


async def test_a_step_shows_what_came_of_it(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100, act=lambda: board.paint(Spot("Your cards", 400, 300))))
    desk = at(board)
    plan, questions = await through(desk, GAME, see(), mouse(150, 120, "the button Deal"))
    assert (results(plan), questions, board.pressed) == (["done", "done"], [], ["Deal"])
    turns = desk.model.asked[-1]
    # The first picture stays: what a service thought since then is bound to it.
    assert pictures(desk) == [len(turns) - 3, len(turns) - 1]
    assert "on “Deal”. The window has changed." in turns[-1]["content"]


async def test_older_pictures_go_all_at_once_and_not_one_by_one(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100))
    desk = at(board)
    await through(desk, GAME, see(), *[mouse(110 + number, 120) for number in range(18)])
    asked = [sum("picture" in turn for turn in turns) for turns in desk.model.asked]
    assert asked == [*range(19), 3]
    old = next(turn for turn in desk.model.asked[-1] if turn["role"] == "tool")
    assert "is an older one, and was taken away" in old["content"]


async def test_a_window_that_says_nothing_is_shown_at_once(at: Desks) -> None:
    desk = at(Board(Spot("Deal", 100, 100)))
    plan, _ = await through(desk, GAME, [("window.read", {"app": "Board"})], mouse(150, 120, "Deal"))
    assert results(plan) == ["done", "done"]
    assert "here is a picture of it" in desk.model.results()[0]


async def test_a_window_with_words_costs_no_picture(at: Desks) -> None:
    desk = at(Contacts())
    await through(desk, "see to what is missing in the window of Contacts", [("window.read", {"app": "Contacts"})])
    assert pictures(desk) == []


# -- how large it is -----------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(900, 600), (1920, 1040), (3840, 2080), (400, 2000), (1568, 1568)])
def test_a_picture_is_no_larger_than_every_model_takes_as_it_is(size: tuple[int, int]) -> None:
    scale = _how_much_smaller(*size)
    width, height = int(size[0] / scale), int(size[1] / scale)
    assert max(width, height) <= 1568 and -(-width // 28) * -(-height // 28) <= 1568
    # And it is hardly smaller than it has to be.
    assert scale == 1 or max(width, height) > 1560 or -(-width // 28) * -(-height // 28) > 1400


async def test_a_point_of_a_smaller_picture_is_the_same_place(at: Desks) -> None:
    board = Board(Spot("Deal", 3000, 1500, 300, 90), wide=3400, high=1900)
    desk = at(board)
    seen: list[str] = []

    def point(turns: list[Any]) -> list[Any]:
        size = turns[-1]["content"].split("of Board, ")[1].split(" points")[0]
        seen.append(size)
        width, height = (int(part) for part in size.split(" by "))
        return mouse(round(3150 / 3400 * width), round(1545 / 1900 * height), "Deal")

    await through(desk, GAME, see(), point)
    assert int(seen[0].split(" by ")[0]) <= 1568
    way, x, y = board.mouse[0]
    assert (way, board.pressed) == ("click", ["Deal"]) and abs(x - 3150) <= 3 and abs(y - 1545) <= 3


# -- what is asked for ---------------------------------------------------------------------------------


@pytest.mark.parametrize("says", [True, False], ids=["the program says it", "it is only painted there"])
@pytest.mark.parametrize("words", ["Buy now", "Delete all", "Send", "Payer", "حذف الكل"])
async def test_what_cannot_be_taken_back_is_asked_whatever_the_model_calls_it(
    at: Desks, words: str, says: bool
) -> None:
    board = Board(Spot(words, 100, 100), says=says)
    desk = at(board)
    _, questions = await through(desk, GAME, see(), mouse(150, 120, "the next card"), answer="refuse")
    assert len(questions) == 1 and words in questions[0], questions
    assert board.mouse == []


async def test_what_the_model_calls_final_is_asked_too(at: Desks) -> None:
    board = Board(Spot("", 100, 100))
    desk = at(board)
    _, questions = await through(desk, GAME, see(), mouse(150, 120, "the red button that deletes the game: Delete"))
    assert len(questions) == 1 and board.mouse == [("click", 150, 120)]


async def test_a_place_that_nobody_can_name_is_asked_for_where_people_talk(at: Desks) -> None:
    """A paper plane without a word sends as surely as “Send” does."""
    board = Board(Spot("", 100, 100), Spot("Salil", 100, 300), title="WhatsApp", app="whatsapp")
    desk = at(board)
    _, questions = await through(desk, GAME, see("WhatsApp"), mouse(150, 320, "the talk"), mouse(150, 120, "an icon"))
    assert len(questions) == 1 and "an icon" in questions[0]


async def test_a_field_is_no_button_whatever_is_written_in_it(at: Desks) -> None:
    """“Send a message” in the field of a chat is what it is for, and a click there only puts the cursor into it."""
    board = Board(Spot("", 100, 100), title="WhatsApp", app="whatsapp")
    desk = at(board)
    field = Control(1, "Send a message", "edit", left=140, top=130, width=200, height=60)
    desk.hands.beneath = lambda window, place: [field]  # type: ignore[method-assign]
    _, questions = await through(desk, GAME, see("WhatsApp"), mouse(150, 120, "the field: Send a message"))
    assert questions == [] and board.mouse == [("click", 150, 120)]


async def test_a_program_in_the_explorer_is_not_started_without_a_yes(at: Desks) -> None:
    board = Board(Spot("setup.exe", 100, 100), Spot("Letters", 100, 300), title="Downloads", app="explorer", says=True)
    desk = at(board)
    _, questions = await through(
        desk, GAME, see("Downloads"), mouse(150, 320, "a folder", "double"), mouse(150, 120, "a file", "double")
    )
    assert len(questions) == 1 and "setup.exe" in questions[0]


@pytest.mark.parametrize(
    ("app", "name", "starts"),
    [
        ("explorer", "invoice.pdf.exe", True),
        ("explorer", "clean.py", True),
        ("explorer", "holiday.jpg", False),
        ("chrome", "setup.msi", True),
        ("chrome", "index.js", False),
        ("code", "main.py", False),
    ],
)
def test_which_names_start_a_program(app: str, name: str, starts: bool) -> None:
    from nexus.infrastructure.hands import Window

    assert limits.starts(Window(1, "x", app), name) is starts


async def test_turning_the_wheel_is_not_asked_for_anywhere(at: Desks) -> None:
    board = Board(Spot("", 100, 100), title="WhatsApp", app="whatsapp")
    desk = at(board)
    _, questions = await through(desk, GAME, see("WhatsApp"), mouse(150, 120, "the talk", "down"))
    assert questions == [] and board.mouse == [("down", 150, 120)]


# -- a point is only good for what the model has seen ---------------------------------------------------


async def test_nobody_points_at_what_they_have_not_seen(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100))
    desk = at(board)
    plan, _ = await through(desk, GAME, [*see(), *mouse(150, 120)], mouse(150, 120))
    # In the same answer as the look, the point was a guess. In the next one it is not.
    assert states(plan) == [("window.see", "done"), ("window.mouse", "done")]
    assert "you have not seen this window yet" in desk.model.results()[1]


async def test_two_points_of_one_picture_hold_while_the_places_stay_as_they_are(at: Desks) -> None:
    board = Board(Spot("One", 100, 100), Spot("Two", 100, 300))
    desk = at(board)
    plan, _ = await through(desk, GAME, see(), [*mouse(150, 120), *mouse(150, 320)])
    assert (results(plan), board.pressed) == (["done"] * 3, ["One", "Two"])


async def test_a_place_that_the_step_before_has_changed_is_not_pressed(at: Desks) -> None:
    def turn() -> None:
        board.wipe()
        board.paint(Spot("Give up", 100, 300))

    board = Board(Spot("One", 100, 100, act=turn), Spot("Two", 100, 300))
    desk = at(board)
    plan, _ = await through(desk, GAME, see(), [*mouse(150, 120), *mouse(150, 320)])
    assert (len(plan.steps), board.pressed) == (2, ["One"])
    assert "looks different now" in desk.model.results()[-1]


async def test_a_window_that_was_moved_is_looked_at_again(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100))
    desk = at(board)

    def moved(turns: list[Any]) -> list[Any]:
        board.at = (300, 200)
        return mouse(150, 120)

    await through(desk, GAME, see(), moved)
    assert board.mouse == [] and "not where it was" in desk.model.results()[-1]


@pytest.mark.parametrize(
    ("script", "said"),
    [
        (mouse(4000, 20), "is not in the picture, which is 900 by 600 points"),
        (mouse(150, 120, "a card", "drag"), "needs the point where it ends"),
        (typed(""), "nothing to type"),
    ],
)
async def test_what_cannot_be_done_is_said(at: Desks, script: list[Any], said: str) -> None:
    desk = at(Board(Spot("Deal", 100, 100)))
    await through(desk, GAME, see(), script)
    assert said in desk.model.results()[-1]


async def test_something_is_pulled_from_one_place_to_another(at: Desks) -> None:
    board = Board(Spot("Seven", 100, 100), Spot("Eight", 500, 300))
    desk = at(board)
    plan, _ = await through(desk, GAME, see(), mouse(150, 120, "the seven", "drag", to_x=550, to_y=320))
    assert board.mouse == [("drag", 150, 120), ("to", 550, 320)]
    assert plan.steps[-1].title == "Drag “Seven” in Board"


async def test_its_pointer_goes_there_while_every_window_of_nexus_is_closed(at: Desks) -> None:
    """The large window drew it, and that one is closed when NEXUS is called from near the clock. So nobody saw where it was
    about to press. Now the service tells the shell itself, and before that, that something will be used soon."""
    desk, out = at(Board(Spot("Seven", 100, 100))), io.StringIO()
    desk.nexus.shell.attach(out)
    await through(desk, GAME, see(), mouse(150, 120))
    first, second = [told for line in out.getvalue().splitlines() if "point" in (told := json.loads(line))["do"]]
    assert first == {"do": "point_soon"}
    # The window begins at 40 and 30, and a point has a ring of 36 around it.
    assert second == {"do": "point", "left": 172, "top": 132, "width": 36, "height": 36, "glides": True}


async def test_a_press_that_changes_nothing_is_not_said_to_have_worked(at: Desks) -> None:
    desk = at(Board(Spot("Deal", 100, 100)))
    await through(desk, GAME, see(), mouse(700, 500, "empty table"))
    assert "Nothing in the picture has changed. The point may lie beside" in desk.model.results()[-1]


# -- typing --------------------------------------------------------------------------------------------


async def test_text_goes_where_the_cursor_is(at: Desks) -> None:
    board = Board(Spot("Cell", 100, 100))
    desk = at(board)
    plan, questions = await through(desk, GAME, see(), mouse(150, 120), typed("Milk", "Bread"))
    assert (results(plan), questions, board.typed_there) == (["done"] * 3, [], "Milk\nBread")
    assert "Typed. The window has changed." in desk.model.results()[-1]


async def test_a_message_is_typed_in_one_line_and_not_sent_by_that(at: Desks) -> None:
    board = Board(Spot("", 100, 100), title="WhatsApp", app="whatsapp")
    desk = at(board)
    plan, questions = await through(
        desk, GAME, see("WhatsApp"), typed("Salam", "labas?"), [("window.press", {"what": "enter"})]
    )
    assert board.typed_there == "Salam labas?"
    # The key that sends it is asked for.
    assert len(questions) == 1 and "Enter" in questions[0]
    assert results(plan) == ["done"] * 3


async def test_a_password_is_never_typed_and_never_shown(at: Desks) -> None:
    board = Board(Spot("Welcome", 100, 100))
    # The program says that it has a field for a password there, whatever it paints.
    board.main.widgets.append(Widget("edit", "Password", password=True))
    desk = at(board)
    board.field = Control(3, "Password", "edit", password=True)
    plan, _ = await through(desk, GAME, see(), typed("hunter2"))
    assert (board.typed_there, plan.steps[-1].state) == ("", StepState.REFUSED)
    looks = desk.nexus.box.vision
    # Its place is black in the picture: 200 by 20 points, from 100 and 100 on the screen.
    hidden = [one for one in desk.hands.look(board.main.id) if limits.of_field(one)]
    look = await looks.look(desk.hands, board.main.id, hidden)
    assert look.drawn.points[72:88, 62:258].max() == 0 and look.drawn.points[60:68, 62:90].max() > 0


# -- a whole answer ------------------------------------------------------------------------------------


async def test_what_was_thought_out_after_a_failed_step_is_not_done(at: Desks) -> None:
    board = Board(Spot("Name", 100, 100))
    desk = at(board)
    await through(desk, GAME, see(), [*mouse(4000, 20), *typed("Walid")])
    assert board.typed_there == ""
    assert "NOT RUN: the step before it did not work" in desk.model.results()[-1]


async def test_a_window_that_is_loading_is_looked_at_again(at: Desks, monkeypatch: pytest.MonkeyPatch) -> None:
    board = Board(Spot("Loading", 100, 100))
    desk = at(board)
    plan, _ = await through(desk, GAME, *[see()] * 4)
    assert states(plan) == [("window.see", "done")] * 4
    monkeypatch.setattr(agents, "MAX_LOOKS", 3)
    plan, _ = await through(desk, GAME, *[see()] * 5)
    assert len(plan.steps) == 3 and "You already asked for exactly this" in desk.model.results()[-1]


async def test_after_a_look_the_other_tools_show_the_window_too(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100))
    board.main.widgets.append(Widget("button", "New game"))
    desk = at(board)
    await through(desk, GAME, see(), [("window.press", {"what": "New game"})])
    assert pictures(desk)[-1] == len(desk.model.asked[-1]) - 1 and board.pressed == ["New game"]


async def test_it_stops_after_a_number_of_steps(at: Desks) -> None:
    board = Board(Spot("Deal", 100, 100))
    desk = at(board)
    plan, _ = await through(desk, GAME, see(), *[mouse(150 + number, 120) for number in range(MOST_FREE + 1)])
    assert len(board.mouse) <= MOST_FREE and plan.steps


def test_a_part_of_a_picture_knows_where_it_is() -> None:
    drawn = Drawn(np.arange(100 * 200 * 3, dtype=np.uint32).reshape(100, 200, 3), 40, 30)
    part = drawn.around((50, 35))
    assert (part.left, part.top, part.points.shape) == (40, 30, (33, 170, 3))
    assert (part.points[5, 10] == drawn.points[5, 10]).all()


# -- what is on the screen -----------------------------------------------------------------------------


async def test_whoever_sees_is_shown_the_window_and_the_screen_is_not_read_into_words(at: Desks) -> None:
    desk = at(Board(Spot("Deal", 100, 100)))
    plan, _ = await through(desk, "is there anything strange in what I am looking at?", [("window.see", {})])
    assert "screen.read" not in desk.model.offered[0]
    assert states(plan) == [("window.see", "done")] and len(pictures(desk)) == 1
    assert "the window “Board”" in desk.model.results()[0]
    blind = at(Board(), model=ScriptedService())
    await through(blind, "is there anything strange in what I am looking at?")
    assert "screen.read" in blind.model.offered[0]


async def test_what_keeps_passwords_is_not_looked_at_with_any_choice(at: Desks) -> None:
    desk = at(Board(Spot("hunter2", 100, 100), title="Vault", app="keepassxc"))
    plan, _ = await through(desk, "is there anything strange in what I am looking at?", [("screen.read", {})], see(""))
    assert states(plan) == [("screen.read", "refused"), ("window.see", "failed")]
    assert pictures(desk) == [] and all("keeps passwords" in result for result in desk.model.results())
