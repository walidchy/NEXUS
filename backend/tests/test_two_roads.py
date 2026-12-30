"""Which road a sentence takes when a model is there, and what comes of it.

The rules are quick, and they work without a network. They keep a sentence only when they read all of it and everything
it names is there. These were taken by them and done wrong, with a model at hand that nobody asked.
"""

import pytest

from nexus.application.operator import KEEP_ON
from nexus.domain.clock import now, stamp
from nexus.domain.plan import Risk, StepState
from nexus.infrastructure.hosts import Application
from nexus.infrastructure.vision import Line
from tests.desk import Desk, states


class Camera:
    """A screen with one window on it."""

    def __init__(self, title: str = "Mail - Google Chrome") -> None:
        self.title = title

    def capture(self) -> tuple[object, str]:
        import numpy as np

        return np.zeros((40, 80, 3), dtype=np.uint8), self.title


class Reader:
    def __init__(self, *lines: str) -> None:
        self.lines = [Line(text, 0, 20 * at, 100, 16, 0.99) for at, text in enumerate(lines)]

    def read(self, picture: object) -> list[Line]:
        return self.lines


def shows(desk: Desk, *lines: str) -> None:
    desk.nexus.box.vision._camera, desk.nexus.box.vision._reader = Camera(), Reader(*lines)


# -- the power of the computer ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "action", "asked"),
    [
        ("shut down the computer", "shut down", "Shut down the computer in 30 seconds"),
        ("turn off my laptop", "shut down", "Shut down the computer in 30 seconds"),
        ("close the computer", "shut down", "Shut down the computer in 30 seconds"),
        ("can you please shut down my computer now", "shut down", "Shut down the computer in 30 seconds"),
        ("طفي البيسي", "shut down", "Ntfi l-PC mn b3d 30 tanya"),
        ("tfi l-pc", "shut down", "Ntfi l-PC mn b3d 30 tanya"),
        ("sedd l pc 3afak", "shut down", "Ntfi l-PC mn b3d 30 tanya"),
        ("éteins l'ordinateur", "shut down", "Éteindre l'ordinateur dans 30 secondes"),
        ("سد البيسي", "shut down", "Ntfi l-PC mn b3d 30 tanya"),
        ("restart my pc", "restart", "Restart the computer in 30 seconds"),
        ("redémarre l'ordinateur", "restart", "Redémarrer l'ordinateur dans 30 secondes"),
        ("put the computer to sleep", "sleep", "Put the computer to sleep"),
        ("mets l'ordinateur en veille", "sleep", "Mettre l'ordinateur en veille"),
        ("نعس البيسي", "sleep", "Nn3es l-PC"),
    ],
)
async def test_the_power_of_the_computer_is_an_order_and_is_asked_first(
    desk: Desk, said: str, action: str, asked: str
) -> None:
    """It asked “Close computer”, and after a yes it said that computer is not running."""
    plan = await desk.begin(said)
    await desk.until_asked(plan)
    found = desk.nexus.runner.find(plan)
    assert found is not None and [step.title for step in found.waiting] == [asked]
    assert desk.host.controlled == [], "nothing happens before the yes"
    desk.answer(plan)
    await desk.nexus.operator.wait()
    assert [done for done, _ in desk.host.controlled] == [action] and desk.model.asked == []


@pytest.mark.parametrize("said", ["lock the computer", "lock my screen", "verrouille le pc", "قفل البيسي"])
async def test_locking_costs_nothing_and_is_done_at_once(desk: Desk, said: str) -> None:
    plan, answer = await desk.ask(said)
    assert states(plan) == [("computer.do", "done")] and desk.host.controlled == [("lock", "")]
    assert (desk.model.asked == [] and "PC" in answer) or "computer" in answer or "ordinateur" in answer


async def test_a_shut_down_can_wait(desk: Desk) -> None:
    plan = await desk.begin("shut down the computer in 20 minutes")
    await desk.until_asked(plan)
    desk.answer(plan)
    await desk.nexus.operator.wait()
    assert desk.host.controlled == [("shut down", "1200")]


@pytest.mark.parametrize("said", ["cancel", "no don't shut it down", "cancel the shut down", "annule"])
async def test_a_shut_down_is_taken_back_with_one_word(desk: Desk, said: str) -> None:
    """It says that “cancel” keeps the computer on, so it has to."""
    plan = await desk.begin("turn off the computer")
    await desk.until_asked(plan)
    desk.answer(plan)
    await desk.nexus.operator.wait()
    assert desk.nexus.operator.goes_down
    _, answer = await desk.ask(said)
    assert desk.host.controlled[-1] == ("cancel shut down", "") and not desk.nexus.operator.goes_down
    assert "computer stays on" in answer or "reste allumé" in answer


async def test_a_word_that_ends_something_else_does_not_touch_the_power(desk: Desk) -> None:
    await desk.ask("cancel")
    assert not desk.nexus.operator.goes_down and desk.host.controlled == []


@pytest.mark.parametrize(
    "said",
    [
        "why does my computer shut down by itself",
        "what happens when I restart my pc during an update",
        "is it bad to turn off the computer with the button",
        "should I restart my pc",
        "do I need to restart my computer?",
        "shut down the computer when the download is done",
    ],
)
async def test_talk_about_the_power_is_no_order(desk: Desk, said: str) -> None:
    desk.plays("An answer.")
    _, answer = await desk.ask(said)
    assert answer == "An answer." and desk.host.controlled == []


# -- closing ----------------------------------------------------------------------------------


@pytest.mark.parametrize("said", ["Close Chrome", "ferme Chrome", "sedd chrome", "سد كروم", "quit google chrome"])
async def test_a_program_is_closed_the_way_its_own_button_does_it(desk: Desk, said: str) -> None:
    """It ended every process of that name, so it had to ask, and unsaved work was lost after a yes."""
    plan, answer = await desk.ask(said)
    assert states(plan) == [("app.close", "done")] and desk.hands.done == [("close", "8")]
    assert desk.model.asked == [] and "Google Chrome" in answer
    assert [window.app for window in desk.hands.windows()] == ["mail"], "and nothing else was closed"


async def test_a_program_that_asks_about_unsaved_work_is_left_to_ask(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("nexus.tools.closing._PATIENCE", 0.05)
    desk.hands.unsaved = {8}
    plan, answer = await desk.ask("close chrome")
    assert states(plan) == [("app.close", "done")]
    assert answer == "Done. Google Chrome is still open. It may be asking you whether to save."


async def test_a_program_is_a_program_wherever_it_runs(desk: Desk) -> None:
    await desk.ask("close chrome on my computer")
    assert desk.hands.done == [("close", "8")] and desk.host.controlled == []
    plan, _ = await desk.ask("is chrome running on my pc")
    assert plan is not None and [(step.tool, step.params) for step in plan.steps] == [
        ("process.check", {"name": "chrome"})
    ]


async def test_a_program_that_is_not_open_is_not_claimed_to_be_closed(desk: Desk) -> None:
    plan, answer = await desk.ask("close spotify")
    assert states(plan) == [("app.close", "failed")] and "Spotify is not open" in answer


async def test_a_window_that_only_talks_about_a_program_stays_open(desk: Desk) -> None:
    """A page called “Spotify” in a browser is not Spotify."""
    from nexus.infrastructure.hands import Window

    desk.hands.open.append(Window(9, "Spotify - Web Player - Google Chrome", "chrome"))
    desk.hands.open.append(Window(10, "Spotify", "ApplicationFrameHost"))
    await desk.ask("close spotify")
    assert desk.hands.done == [("close", "10")], "the window that Windows draws for the application from the Store"


@pytest.mark.parametrize("said", ["force close chrome", "kill chrome", "tue chrome"])
async def test_ending_a_program_by_force_stays_a_question(desk: Desk, said: str) -> None:
    plan = await desk.begin(said)
    await desk.until_asked(plan)
    found = desk.nexus.runner.find(plan)
    assert found is not None and found.waiting[0].risk is Risk.DESTRUCTIVE
    assert "Google Chrome" in found.waiting[0].title and desk.hands.done == []
    desk.answer(plan, "refuse")
    await desk.nexus.operator.wait()


async def test_what_the_system_needs_is_never_ended(desk: Desk) -> None:
    plan, _ = await desk.ask("force close explorer")
    assert states(plan) == [("app.close", "refused")]


async def test_a_model_closes_the_same_way(desk: Desk) -> None:
    desk.plays([("app.close", {"app": "chrome"})], "Chrome is closed.")
    plan, _ = await desk.ask("I am done with the browser, close whatever I have open in it")
    assert states(plan) == [("app.close", "done")] and desk.hands.done == [("close", "8")]


# -- names nobody goes by ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "open the last file I downloaded",  # it looked for File Explorer
        "open VS Code in my NEXUS project",  # no project of that name is known here
        "open my portfolio",
        "ouvre mon cv",
        "open photoshop",
        "search there for tea",
        "start the backend",
    ],
)
async def test_a_name_that_nothing_here_goes_by_is_for_the_model(desk: Desk, said: str) -> None:
    desk.plays("An answer.")
    _, answer = await desk.ask(said)
    assert answer == "An answer." and desk.host.opened == []


async def test_without_a_model_it_still_asks_what_a_name_means(desk: Desk) -> None:
    desk.nexus.mind.model = None
    _, answer = await desk.ask("open my portfolio")
    assert "I don't know what your portfolio is yet" in answer


async def test_a_file_that_was_found_is_opened_and_a_program_is_not(desk: Desk) -> None:
    """“Open the last file I downloaded” needs something to open it with."""
    (desk.home / "Downloads" / "invoice.pdf").write_text("x")
    (desk.home / "Downloads" / "setup.exe").write_text("x")
    desk.plays([("files.open", {"path": "Downloads/invoice.pdf"})], "It is open.")
    plan, _ = await desk.ask("open the last file I downloaded")
    assert states(plan) == [("files.open", "done")] and desk.host.opened == [str(desk.home / "Downloads/invoice.pdf")]
    desk.plays([("files.open", {"path": "Downloads/setup.exe"})], "I cannot open that one.")
    plan, _ = await desk.ask("open the last file I downloaded")
    assert states(plan) == [("files.open", "failed")] and len(desk.host.opened) == 1


@pytest.mark.parametrize(
    "said", ["open VS Code in my Shop project", "open my Shop project in VS Code", "7ell vs code f shop"]
)
async def test_a_project_opens_in_the_editor_that_was_named(desk: Desk, said: str) -> None:
    """It answered: I don't know what your VS Code in my Shop project is yet."""
    folder = desk.home / "code" / "shop"
    folder.mkdir(parents=True)
    (folder / "requirements.txt").write_text("flask\n")
    desk.nexus.scan(folder.parent)
    desk.nexus.box.applications.append(Application("visual studio code", "Visual Studio Code", "code", "code.exe"))
    plan, _ = await desk.ask(said)
    assert plan is not None and [(step.tool, step.params) for step in plan.steps] == [
        ("project.open", {"project": "shop", "editor": "code"})
    ]
    assert desk.host.opened == [str(folder)] and desk.model.asked == []


# -- music where it was asked for -------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    ["play Drake on Spotify", "tle9 liya Drake f spotify", "mets Drake sur Spotify", "lance Drake sur Spotify"],
)
async def test_music_is_looked_for_in_the_program_that_was_named(desk: Desk, said: str) -> None:
    """It opened YouTube, and looked for “Drake on Spotify” there."""
    await desk.ask(said)
    assert desk.host.opened == ["spotify:search:Drake"] and desk.model.asked == []


async def test_without_the_program_its_page_is_opened(desk: Desk) -> None:
    desk.nexus.box.applications[:] = [app for app in desk.nexus.box.applications if app.name != "Spotify"]
    await desk.ask("play Daft Punk on Spotify")
    await desk.ask("play Daft Punk on YouTube")
    assert desk.host.opened == [
        "https://open.spotify.com/search/Daft%20Punk",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    ]


@pytest.mark.parametrize("address", ["file:///etc/passwd", "ms-settings:", "javascript:alert(1)", "spotifyx:search:a"])
async def test_no_other_kind_of_address_is_opened(desk: Desk, address: str) -> None:
    desk.plays([("web.open", {"address": address})], "I cannot.")
    plan, _ = await desk.ask("show me this page")
    assert states(plan) == [("web.open", "refused")] and desk.host.opened == []


# -- the screen -------------------------------------------------------------------------------


SCREEN = [
    "what's on my screen",
    "what is on my screen?",
    "what do you see on my screen",
    "summarize what is on the screen",
    "qu'est-ce qu'il y a sur mon écran ?",
    "chno kayn f l-ecran",
    "شنو كاين فالشاشة",
]


@pytest.mark.parametrize("said", SCREEN)
async def test_a_question_about_the_screen_offers_its_switch_and_is_answered_after_a_yes(desk: Desk, said: str) -> None:
    """It answered: operating other applications is off."""
    shows(desk, "Your order has shipped")
    desk.model.needs_help = False  # type: ignore[misc]
    reply = await desk.nexus.operator.submit(said)
    assert reply.plan is None and desk.model.asked == [] and not desk.nexus.settings.current.vision
    assert reply.message["data"]["suggestion"]
    desk.plays([("screen.read", {})], "A mail says that your order has shipped.")
    yes = await desk.nexus.operator.submit("yes", reply.conversation)
    assert yes.plan is not None
    await desk.nexus.operator.wait()
    assert desk.nexus.settings.current.vision and desk.nexus.audit.read(kind="settings.vision")
    plan = desk.nexus.operator.finished(str(yes.plan["id"]))
    assert states(plan) == [("screen.read", "done")]
    assert desk.model.asked[0][-1]["content"].endswith(said), "the question that waited is the one that is answered"


async def test_the_button_under_the_offer_does_the_same(desk: Desk) -> None:
    shows(desk, "Your order has shipped")
    desk.nexus.mind.model = None
    offered = await desk.nexus.operator.submit("what's on my screen")
    done = await desk.nexus.operator.submit(offered.message["data"]["suggestion"], offered.conversation)
    assert done.plan is not None
    await desk.nexus.operator.wait()
    said = desk.nexus.conversations.messages(offered.conversation)[-1]["text"]
    assert said == "In front of you is Mail - Google Chrome. It says: Your order has shipped"


async def test_whoever_says_no_is_left_alone(desk: Desk) -> None:
    await desk.ask("what's on my screen")
    await desk.ask("no", go_on=True)
    assert not desk.nexus.settings.current.vision


async def test_a_yes_much_later_turns_nothing_on(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("nexus.application.operator._SUGGESTION_SECONDS", -1.0)
    desk.plays("Yes what?")
    await desk.ask("what's on my screen")
    await desk.ask("yes", go_on=True)
    assert not desk.nexus.settings.current.vision


async def test_whoever_thinks_elsewhere_is_told_what_leaves(desk: Desk) -> None:
    desk.model.private, desk.model.called = False, "Claude"  # type: ignore[misc]
    _, answer = await desk.ask("what's on my screen")
    assert "What I read on it goes to Claude" in answer
    # With full access it is shown the window itself.
    desk.model.sees = True  # type: ignore[misc]
    desk.nexus.settings.update({"trust": "full", "desktop_control": True})
    _, answer = await desk.ask("what's on my screen")
    assert "A picture of the window goes to Claude" in answer


async def test_the_error_on_the_screen_needs_the_same_switch(desk: Desk) -> None:
    _, answer = await desk.ask("explain the error on my screen")
    assert answer.startswith("I cannot see your screen")


@pytest.mark.parametrize("said", ["explain how a touch screen works", "what is the best screen for a designer"])
async def test_a_question_about_screens_is_an_ordinary_one(desk: Desk, said: str) -> None:
    desk.plays("An answer.")
    _, answer = await desk.ask(said)
    assert answer == "An answer."


# -- a kind word ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("thank you", "You're welcome."),
        ("thanks a lot nexus", "You're welcome."),
        ("merci beaucoup", "Avec plaisir."),
        ("chokran", "Bla jmil."),
        ("شكرا بزاف", "Bla jmil."),
    ],
)
async def test_thanks_get_a_short_answer_and_no_greeting(desk: Desk, said: str, answer: str) -> None:
    """They got “Good evening. What do you need?”."""
    desk.nexus.settings.update({"interface": {"name": "Sam"}})
    assert await desk.ask(said) == (None, answer) and desk.model.asked == []


async def test_a_greeting_is_still_one(desk: Desk) -> None:
    _, answer = await desk.ask("hello")
    assert "What do you need?" in answer and desk.model.asked == []


@pytest.mark.parametrize("said", ["open visual studio code", "ouvre visual studio code", "7ell vs code"])
async def test_a_name_of_several_words_is_known_whole(desk: Desk, said: str) -> None:
    """“Visual” means nothing by itself, so the model was asked to open the editor."""
    desk.nexus.box.applications.append(Application("vs", "Visual Studio Code", "code", "code.exe"))
    await desk.ask(said)
    assert desk.host.opened == ["vs"] and desk.model.asked == []


# -- the rules that stay ----------------------------------------------------------------------


async def test_it_says_when_a_shut_down_comes_and_how_to_stop_it(desk: Desk) -> None:
    plan = await desk.begin("shut down the computer")
    await desk.until_asked(plan)
    desk.answer(plan)
    await desk.nexus.operator.wait()
    done = desk.nexus.plans.get(plan)
    assert done is not None and done.steps[0].data["goes_down_at"] > stamp(now())
    said = desk.nexus.conversations.messages(done.conversation)[-1]["text"]
    assert said == "Done. The computer shuts down in 30 seconds. Say “cancel” to keep it on."


async def test_elsewhere_than_on_windows_it_says_that_it_cannot(desk: Desk) -> None:
    desk.host.refuse = "NEXUS can only do this on Windows."
    plan = await desk.begin(KEEP_ON)
    await desk.nexus.operator.wait()
    done = desk.nexus.plans.get(plan)
    assert done is not None and done.steps[0].state is StepState.FAILED and not desk.nexus.operator.goes_down
