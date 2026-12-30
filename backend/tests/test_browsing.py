"""What is asked of a browser all day: some music, words for its search bar, this tab away, back to where I was.

Every sentence here went to a model or did something else: “type lofi in the search” wrote “lofi in the search”, “close this
tab” closed the window with all of its tabs, and “play some music” asked back which.
"""

import pytest

from nexus.domain.language.grammar import Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.types import Kind, Verb
from nexus.infrastructure.hands import Control, HandsError, Window
from nexus.infrastructure.hosts import Application
from nexus.tools.pages import is_browser, site_of
from tests.desk import Desk, states
from tests.fakes import FakeHands
from tests.test_natural import CATALOGUE

GRAMMAR = Grammar(CATALOGUE)
CHROME = " - Google Chrome"


class Browser(FakeHands):
    """A window for each list of pages. The first page of a list is the one that is seen at the beginning."""

    def __init__(self, *windows: list[str], app: str = "chrome") -> None:
        super().__init__()
        self.pages, self.app = [list(pages) for pages in windows], app
        self.seen = [0 for _ in windows]
        self.asks = False

    def windows(self) -> list[Window]:
        shown = [(at, pages[self.seen[at]]) for at, pages in enumerate(self.pages) if pages]
        return [Window(at, page + CHROME, self.app) for at, page in shown]

    def controls(self, window: int) -> list[Control]:
        strip = [
            Control(at, f"{page} - Audio playing", "tab", left=at * 100, top=0, width=90, height=30)
            for at, page in enumerate(self.pages[window])
        ]
        return [Control(90, "Videos", "tab", left=40, top=400, width=90, height=30), *strip]

    def keys(self, window: int, combination: str) -> None:
        super().keys(window, combination)
        pages, _, key = self.pages[window], *combination.partition("+")[1:]
        if key.isdigit():
            self.seen[window] = int(key) - 1
        elif key == "tab":
            self.seen[window] = (self.seen[window] + 1) % len(pages)
        elif key == "w" and not self.asks:
            pages.pop(self.seen[window])
            self.seen[window] = min(self.seen[window], max(len(pages) - 1, 0))


def read(said: str) -> list[tuple[str, str | None, str | None]]:
    """Every goal of a sentence, which has to be read whole, without a model."""
    found = GRAMMAR.read(said)
    assert plain(GRAMMAR, found), f"{said!r}: {found.goals} {found.unclear}"
    return [
        (goal.verb.value, goal.target.label if goal.target else goal.destination, goal.text) for goal in found.goals
    ]


# -- some music -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "where"),
    [
        ("play some music", None),
        ("play me a song", None),
        ("put on some music", None),
        ("put some music on, please", None),
        ("turn the music on", None),
        ("play something nice", None),
        ("play some music on YouTube", "YouTube"),
        ("open YouTube and play some music", "YouTube"),
        ("mets un peu de musique", None),
        ("mets de la musique sur YouTube", "YouTube"),
        ("ouvre YouTube et mets de la musique", "YouTube"),
        ("joue-moi quelque chose", None),
        ("tu peux mettre de la musique", None),
        ("bghit nsme3 chi musique", None),
        ("tle9 liya chi musique", None),
        ("khdem lmusique", None),
        ("ch3el liya lmusique", None),
        ("khdem liya musique f youtube", "YouTube"),
        ("7ell youtube w tle9 chi musique", "YouTube"),
        ("طلق ليا شي موسيقى", None),
        ("طلق ليا موسيقى فيوتيوب", "YouTube"),
        ("حل يوتيوب وطلق ليا شي أغنية", "YouTube"),
    ],
)
def test_some_music_is_no_question(said: str, where: str | None) -> None:
    assert read(said) == [("play", where, "music mix")]


@pytest.mark.parametrize(
    ("said", "what"),
    [
        ("mets du Coran sur YouTube", "Coran"),
        ("mets Drake sur YouTube", "Drake"),
        ("dir liya Saad Lamjarred f youtube", "Saad Lamjarred"),
        ("دير ليا قرآن فيوتيوب", "قرآن"),
        ("خدم ليا سعد لمجرد فيوتيوب", "سعد لمجرد"),
        ("play some jazz on YouTube", "jazz"),
        ("tle9 liya chi 7aja dyal Stormy f youtube", "Stormy"),
    ],
)
def test_a_verb_that_opens_anything_puts_on_what_it_names(said: str, what: str) -> None:
    assert read(said) == [("play", "YouTube", what)]


@pytest.mark.parametrize(
    ("said", "where", "what"),
    [
        ("lance une vidéo de MrBeast", None, "vidéo de MrBeast"),
        ("طلق ليا فيديو ديال مستر بيست", None, "فيديو ديال مستر بيست"),
        ("play this song on YouTube: Lm3allem", "YouTube", "Lm3allem"),
        ("طلق ليا هاد الاغنية سعد لمجرد لمعلم", None, "سعد لمجرد لمعلم"),
    ],
)
def test_a_video_or_a_song_by_its_name(said: str, where: str | None, what: str) -> None:
    assert read(said) == [("play", where, what)]


def test_some_video_is_chosen_by_the_user() -> None:
    assert read("tle9 liya chi video f youtube") == [("open", "YouTube", None)]


@pytest.mark.parametrize(
    ("said", "opened"),
    [
        ("open YouTube Music", "YouTube Music"),
        ("open my music folder", "Music"),
        ("open my music app", "Spotify"),
        ("I want to listen to some music, open my music app", "Spotify"),
        ("ouvre le dossier musique", "Music"),
        ("dir liya youtube f chrome", "YouTube"),
        ("start Chrome on YouTube", "Google Chrome"),
    ],
)
def test_the_name_of_a_place_is_no_song(said: str, opened: str) -> None:
    (goal,) = GRAMMAR.read(said).goals
    assert (goal.verb, goal.target and goal.target.label) == (Verb.OPEN, opened)


@pytest.mark.parametrize("said", ["open the program that is open", "play something in the program that is open"])
def test_what_is_open_is_not_called_open(said: str) -> None:
    """It was taken for OpenAI, and the page of ChatGPT came up."""
    found = GRAMMAR.read(said)
    assert not any(goal.target and goal.target.label == "ChatGPT" for goal in found.goals), found


def test_openai_is_still_known() -> None:
    (goal,) = GRAMMAR.read("open OpenAI").goals
    assert goal.target and goal.target.label == "ChatGPT"


@pytest.mark.parametrize("said", ["play some music on Spotify", "play my favourite song", "play"])
def test_it_asks_where_it_can_start_nothing_or_does_not_know(said: str) -> None:
    found = GRAMMAR.read(said)
    assert not found.goals and [item.reason for item in found.unclear] == ["no_song"]


async def test_the_music_goes_on_where_it_was_stopped(desk: Desk) -> None:
    await desk.ask("pause the music")
    await desk.ask("play the music", go_on=True)
    assert desk.host.media == ["pause", "resume"]
    await desk.ask("mute the sound", go_on=True)
    await desk.ask("turn the music on", go_on=True)
    assert desk.host.media[2:] == ["mute", "unmute"] and desk.host.opened == []


# -- words for the search bar ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "where", "what"),
    [
        ("type lofi music in the search bar", "here", "lofi music"),
        ("type hello in the search", "here", "hello"),
        ("type cats into the search box and press enter", "here", "cats"),
        ("write cats in the YouTube search", "YouTube", "cats"),
        ("type how to cook rice in the Google search bar", "Google", "how to cook rice"),
        ('type "dark mode" in the search bar', "here", "dark mode"),
        ("search for cats in the search bar", "here", "cats"),
        ("open YouTube and type lofi in the search bar", "YouTube", "lofi"),
        ("open youtube and type in the search bar lofi hip hop", "YouTube", "lofi hip hop"),
        ("in the search bar, type weather in Rabat", "here", "weather in Rabat"),
        ("dans la barre de recherche, tape météo Rabat", "here", "météo Rabat"),
        ("écris chats dans la barre de recherche", "here", "chats"),
        ("tape recette de tajine dans la barre de recherche YouTube", "YouTube", "recette de tajine"),
        ("ouvre YouTube, tape lofi dans la recherche et appuie sur entrée", "YouTube", "lofi"),
        ("kteb liya lofi f la recherche", "here", "lofi"),
        ("kteb liya mr beast f recherche dyal youtube", "YouTube", "mr beast"),
        ("kteb f search dyal youtube mr beast", "YouTube", "mr beast"),
        ("7ell youtube w kteb f recherche lofi", "YouTube", "lofi"),
        ("تايبي ليا ف السيرش مستر بيست", "here", "مستر بيست"),
        ("كتب ف البحث وصفة الطاجين", "here", "وصفة الطاجين"),
        ("كتب ليا فالسيرش ديال يوتيوب مستر بيست", "YouTube", "مستر بيست"),
        ("حل ليا يوتيوب وتايبي ليا سعد لمجرد ف السيرش", "YouTube", "سعد لمجرد"),
        ("سيرشي ليا ف يوتيوب على مستر بيست", "YouTube", "مستر بيست"),
        ("serchi liya 3la mr beast f youtube", "YouTube", "mr beast"),
    ],
)
def test_who_types_into_a_search_bar_wants_to_see_what_is_found(said: str, where: str, what: str) -> None:
    assert read(said) == [("search", where, what)]


@pytest.mark.parametrize(
    ("said", "where", "what"),
    [
        ("Go to YouTube and look for Mr Beast", "YouTube", "Mr Beast"),
        ("go on YouTube and type Mr Beast", "YouTube", "Mr Beast"),
        ("حل ليا يوتيوب وكتب ليا سعد لمجرد", "YouTube", "سعد لمجرد"),
        ("سير ليوتيوب وقلب على سعد لمجرد", "YouTube", "سعد لمجرد"),
        ("fais une recherche sur Google restaurants Rabat", "Google", "restaurants Rabat"),
        ("google restaurants in Rabat", "Google", "restaurants in Rabat"),
        ("قلب فجوجل على مطاعم فالرباط", "Google", "مطاعم فالرباط"),
    ],
)
def test_what_is_said_right_after_a_site_was_opened_is_looked_for_there(said: str, where: str, what: str) -> None:
    assert read(said) == [("search", where, what)]


@pytest.mark.parametrize(
    "said", ["open Google and write a letter to Karim", "open Gmail and write Karim that I am late"]
)
def test_a_letter_is_not_looked_for(said: str) -> None:
    found = GRAMMAR.read(said)
    assert not plain(GRAMMAR, found) and all(goal.verb is not Verb.SEARCH for goal in found.goals)


def test_another_order_may_follow_the_search() -> None:
    assert read("type lofi in the search bar and open GitHub") == [("search", "here", "lofi"), ("open", "GitHub", None)]
    assert read("open GitHub, then type nexus in the search bar and hit enter") == [("search", "GitHub", "nexus")]


@pytest.mark.parametrize(
    ("said", "verb"),
    [
        ("type hello in Notepad", "control"),
        ("type hello", "control"),
        ("write a note about the search engine", "create"),
        ("search for the best search engine on Google", "search"),
    ],
)
def test_other_things_are_typed_as_before(said: str, verb: str) -> None:
    (goal,) = GRAMMAR.read(said).goals
    assert (goal.verb.value, goal.destination) == (verb, None)


def test_a_search_without_its_words_waits_for_them(desk: Desk) -> None:
    assert desk.nexus.operator.begun("type in the search bar") and desk.nexus.operator.begun("kteb f recherche")
    assert not desk.nexus.operator.begun("type lofi in the search bar")


@pytest.mark.parametrize(
    ("app", "title", "opened"),
    [
        ("chrome", "Home - YouTube - Google Chrome", "https://www.youtube.com/results?search_query=lofi+music"),
        (
            "msedge",
            "(2) YouTube - Profile 1 - Microsoft\u200b Edge",
            "https://www.youtube.com/results?search_query=lofi+music",
        ),
        ("chrome", "nexus - Recherche Google - Google Chrome", "https://www.google.com/search?q=lofi+music"),
        ("chrome", "Some page - Google Chrome", "https://www.google.com/search?q=lofi+music"),
        ("Spotify", "Spotify Premium", "spotify:search:lofi%20music"),
        ("explorer", "Downloads - File Explorer", "https://www.google.com/search?q=lofi+music"),
    ],
)
async def test_the_search_bar_is_that_of_the_page_in_front(desk: Desk, app: str, title: str, opened: str) -> None:
    desk.hands.open = [Window(3, title, app), *desk.hands.open]
    await desk.ask("type lofi music in the search bar")
    assert desk.host.opened == [opened] and desk.hands.done == [] and desk.model.asked == []


async def test_what_is_found_comes_in_the_browser_that_is_in_front(desk: Desk) -> None:
    """Another one may be the browser that Windows uses for everything."""
    edge = Application("microsoft edge", "Microsoft Edge", "msedge", "msedge.exe")
    desk.nexus.box.applications[:] = [*desk.host.applications(), edge]
    desk.hands.open = [Window(3, "Home - YouTube - Microsoft Edge", "msedge"), *desk.hands.open]
    await desk.ask("type lofi in the search bar")
    assert desk.host.browsers == ["Microsoft Edge"]


async def test_the_field_of_another_program_is_written_into_when_that_is_allowed(desk: Desk) -> None:
    desk.nexus.settings.update({"desktop_control": True})
    desk.hands.open = [Window(3, "Downloads - File Explorer", "explorer")]
    desk.hands.items = [Control(1, "Search Downloads", "edit", width=200, height=20)]
    plan, _ = await desk.ask("type invoice in the search bar")
    assert states(plan) == [("desktop.type", "done")] and desk.hands.done == [("write", "invoice")]


async def test_without_a_window_it_is_looked_for_on_the_web(desk: Desk) -> None:
    desk.hands.open = []
    await desk.ask("kteb liya lofi f la recherche")
    assert desk.host.opened == ["https://www.google.com/search?q=lofi"]


# -- a page away, and back ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "closed"),
    [
        ("close YouTube", "YouTube"),
        ("close the YouTube tab", "YouTube"),
        ("ferme l'onglet YouTube", "YouTube"),
        ("sedd liya youtube", "YouTube"),
        ("سد يوتيوب", "YouTube"),
        ("close GitHub, please", "GitHub"),
    ],
)
def test_a_website_is_closed_by_its_name(said: str, closed: str) -> None:
    (goal,) = GRAMMAR.read(said).goals
    assert (goal.verb, goal.target and goal.target.kind, goal.target and goal.target.label) == (
        Verb.STOP,
        Kind.SITE,
        closed,
    )
    assert plain(GRAMMAR, GRAMMAR.read(said))


async def test_only_the_page_is_closed_and_not_the_browser(desk: Desk) -> None:
    hands = desk.nexus.box.hands = Browser(["Inbox - Gmail"], ["lofi - YouTube", "News"])
    plan, answer = await desk.ask("close YouTube")
    assert states(plan) == [("app.close", "done")] and "YouTube" in answer
    assert hands.pages == [["Inbox - Gmail"], ["News"]] and desk.model.asked == []


async def test_a_page_behind_another_one_is_found_by_its_tab(desk: Desk) -> None:
    hands = desk.nexus.box.hands = Browser(["Inbox - Gmail", "News", "lofi - YouTube"])
    await desk.ask("سد يوتيوب")
    assert hands.pages == [["Inbox - Gmail", "News"]]
    assert hands.done == [("focus", "0"), ("keys", "ctrl+3"), ("keys", "ctrl+w")]


async def test_every_page_of_it_is_closed_and_the_others_stay(desk: Desk) -> None:
    hands = desk.nexus.box.hands = Browser(["YouTube", "News", "cats - YouTube"], ["lofi - YouTube"], ["Notes", "News"])
    _, answer = await desk.ask("close YouTube")
    assert hands.pages == [["News"], [], ["Notes", "News"]] and "YouTube" in answer


async def test_a_tab_is_closed_or_shown_by_the_words_of_its_title(desk: Desk) -> None:
    hands = desk.nexus.box.hands = Browser(["Inbox - Gmail", "Student index form - Google Docs", "NEXUS - GitHub"])
    desk.plays([("browser.tab", {"do": "close", "name": "index form"})], "It is closed.")
    plan, _ = await desk.ask("could you please get rid of that index form thing in my browser")
    assert states(plan) == [("browser.tab", "done")] and hands.pages == [["Inbox - Gmail", "NEXUS - GitHub"]]
    desk.plays([("browser.tab", {"do": "show", "name": "github"})], "There it is.")
    await desk.ask("bring me back to where my repository is in the browser, would you")
    assert hands.seen == [1]


async def test_a_tab_that_is_not_there_is_answered_with_those_that_are(desk: Desk) -> None:
    desk.nexus.box.hands = Browser(["Inbox - Gmail", "News"])
    desk.plays([("browser.tab", {"do": "close", "name": "index form"})], "It is not open.")
    plan, _ = await desk.ask("could you please get rid of that index form thing in my browser")
    assert plan and "Open are: Inbox - Gmail; News" in str(plan.steps[0].error)


async def test_the_eleventh_tab_is_reached_as_well(desk: Desk) -> None:
    others = [f"Page {number}" for number in range(12)]
    hands = desk.nexus.box.hands = Browser([*others[:10], "lofi - YouTube", *others[10:]])
    await desk.ask("close YouTube")
    assert hands.pages == [others]


async def test_a_page_that_is_not_open_is_said_to_be_so(desk: Desk) -> None:
    hands = desk.nexus.box.hands = Browser(["Inbox - Gmail"])
    plan, answer = await desk.ask("close YouTube")
    assert states(plan) == [("app.close", "failed")] and "YouTube is not open" in answer and hands.done == []


async def test_the_window_that_goes_with_its_last_tab_while_it_is_read_was_closed(desk: Desk) -> None:
    class Going(Browser):
        gone = False

        def keys(self, window: int, combination: str) -> None:
            super().keys(window, combination)
            if combination == "ctrl+w":
                # It is still in the list of windows, and has no answer any more.
                self.pages[window], self.gone = ["lofi - YouTube"], True

        def controls(self, window: int) -> list[Control]:
            if self.gone:
                self.pages[window] = []
                raise HandsError("This window was closed.")
            return super().controls(window)

    desk.nexus.box.hands = Going(["lofi - YouTube"])
    plan, _ = await desk.ask("close YouTube")
    assert states(plan) == [("app.close", "done")]


async def test_a_page_that_asks_first_is_still_open(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("nexus.tools.tabs._PATIENCE", 0.2)
    hands = desk.nexus.box.hands = Browser(["Draft - Google Docs"])
    hands.asks = True
    _, answer = await desk.ask("close Google Docs")
    assert "still open" in answer


async def test_one_tab_is_not_the_whole_window(desk: Desk) -> None:
    desk.nexus.settings.update({"desktop_control": True})
    hands = desk.nexus.box.hands = Browser(["lofi - YouTube", "News"])
    plan, _ = await desk.ask("close this tab")
    assert states(plan) == [("desktop.close", "done")] and hands.pages == [["News"]]
    assert plan and plan.steps[0].evidence[0].label == "The tab is closed"


@pytest.mark.parametrize("said", ["close the browser", "ferme le navigateur", "سد المتصفح"])
async def test_the_browser_is_the_one_that_is_open(desk: Desk, said: str) -> None:
    desk.hands.open = [Window(3, "Notes", "notepad"), Window(4, "News - Mozilla Firefox", "firefox"), *desk.hands.open]
    await desk.ask(said)
    assert desk.hands.done == [("close", "4")] and desk.model.asked == []


async def test_no_browser_to_close_is_said(desk: Desk) -> None:
    desk.hands.open = [Window(3, "Notes", "notepad")]
    _, answer = await desk.ask("close the browser")
    assert desk.hands.done == [] and "No browser is open" in answer


@pytest.mark.parametrize(
    ("said", "opened"),
    [
        ("open Chrome and go to YouTube", [("YouTube", "Google Chrome")]),
        ("حل ليا كروم وسير ليوتيوب", [("YouTube", "Google Chrome")]),
        ("open a new tab and go to YouTube", [("YouTube", None)]),
        ("open YouTube in a new tab", [("YouTube", None)]),
        ("open Chrome and Spotify", [("Google Chrome", None), ("Spotify", None)]),
    ],
)
def test_a_page_opens_once_and_in_the_browser_that_was_opened_for_it(
    said: str, opened: list[tuple[str, str | None]]
) -> None:
    found = GRAMMAR.read(said)
    assert plain(GRAMMAR, found)
    assert [(goal.target and goal.target.label, goal.using and goal.using.label) for goal in found.goals] == opened


async def test_next_is_the_next_song_while_one_plays(desk: Desk) -> None:
    await desk.ask("pause the music")
    for said in ("next", "لي من بعد", "suivante", "play the next one", "mets la suivante"):
        await desk.ask(said, go_on=True)
    assert desk.host.media == ["pause", *["next"] * 5] and desk.model.asked == []


@pytest.mark.parametrize(
    "said",
    [
        "play a game with me",
        "play a game of cards for me in the program that is open",
        "play chess",
        "Jarvis, play the game",
        "joue une partie d'échecs avec moi",
        "l3eb m3aya chtrenj",
    ],
)
def test_a_game_is_not_looked_for_among_the_songs(said: str) -> None:
    found = GRAMMAR.read(said)
    assert not found.goals, found.goals
    assert {item.reason for item in found.unclear} == {"no_action"}


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        ("play Game of Thrones theme", "Game of Thrones theme"),
        ("play the game of thrones soundtrack", "game of thrones"),
        ("play Wicked Game", "Wicked Game"),
        ("play the Champions League match highlights", "Champions League match highlights"),
    ],
)
def test_a_name_with_a_game_in_it_is_played(said: str, wanted: str) -> None:
    [goal] = GRAMMAR.read(said).goals
    assert goal.verb is Verb.PLAY and wanted.casefold() in (goal.text or "").casefold(), goal


def test_play_next_is_no_song_of_that_name_and_next_to_me_is_one() -> None:
    assert [read(said) for said in ("play next", "play the next one", "play Next to Me")] == [
        [("media", None, "next")],
        [("media", None, "next")],
        [("play", None, "Next to Me")],
    ]


@pytest.mark.parametrize(
    "said", ["louder", "a bit louder please", "make it quieter", "softer", "plus fort", "un peu moins fort"]
)
def test_louder_needs_no_model(said: str) -> None:
    assert [verb for verb, *_ in read(said)] == ["volume"]


@pytest.mark.parametrize("said", ["close this", "ferme ça", "sedd hadchi", "سد هادشي", "close the video"])
async def test_what_is_not_named_is_what_the_user_looks_at(desk: Desk, said: str) -> None:
    """The page in a browser, and not the other nine behind it. The window of any other program."""
    desk.nexus.settings.update({"desktop_control": True})
    hands = desk.nexus.box.hands = Browser(["lofi - YouTube", "News"])
    await desk.ask(said)
    assert hands.pages == [["News"]] and desk.model.asked == []
    hands = desk.nexus.box.hands = FakeHands()
    await desk.ask(said)
    assert hands.done == [("close", "7")]


async def test_a_window_that_is_said_to_be_one_is_closed_with_all_its_pages(desk: Desk) -> None:
    desk.nexus.settings.update({"desktop_control": True})
    hands = desk.nexus.box.hands = Browser(["lofi - YouTube", "News"])
    await desk.ask("close this window, please")
    assert hands.done == [("close", "0")]


@pytest.mark.parametrize("said", ["close all the tabs", "close all windows"])
def test_all_the_tabs_are_not_everything_nexus_has_started(said: str) -> None:
    assert not plain(GRAMMAR, GRAMMAR.read(said))


@pytest.mark.parametrize("said", ["turn off the video", "tfi lvideo", "éteins la vidéo"])
def test_a_video_that_is_turned_off_is_no_website(said: str) -> None:
    assert read(said) == [("media", None, "pause")]


async def test_close_it_is_about_what_was_just_opened(desk: Desk) -> None:
    await desk.ask("open YouTube")
    hands = desk.nexus.box.hands = Browser(["News"], ["YouTube", "Other"])
    await desk.ask("sedd hadchi", go_on=True)
    assert hands.pages == [["News"], ["Other"]]


@pytest.mark.parametrize(
    ("said", "done"),
    [("صغر النافذة", "minimise"), ("كبر النافذة", "maximise"), ("make the window bigger", "maximise")],
)
async def test_the_window_in_front_becomes_smaller_and_bigger(desk: Desk, said: str, done: str) -> None:
    desk.nexus.settings.update({"desktop_control": True})
    await desk.ask(said)
    assert desk.hands.done == [(done, "7")] and desk.model.asked == []


@pytest.mark.parametrize(
    ("said", "keys"),
    [
        ("go back", "alt+left"),
        ("retour", "alt+left"),
        ("rje3 lour", "alt+left"),
        ("رجع", "alt+left"),
        ("go to the previous page", "alt+left"),
        ("rje3 l page li 9bel", "alt+left"),
        ("رجع للصفحة اللي قبل", "alt+left"),
        ("reload this page, please", "f5"),
        ("full screen", "f11"),
        ("mets en plein écran", "f11"),
        ("7ell liya chi onglet jdid", "ctrl+t"),
        ("حل طاب جديد", "ctrl+t"),
    ],
)
async def test_the_keys_that_every_browser_knows(desk: Desk, said: str, keys: str) -> None:
    desk.nexus.settings.update({"desktop_control": True})
    await desk.ask(said)
    assert desk.hands.done == [("keys", keys)] and desk.model.asked == []


# -- which page a browser shows -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "site"),
    [
        ("lofi hip hop - YouTube - Google Chrome", "youtube"),
        ("YouTube — Mozilla Firefox", "youtube"),
        ("lofi - YouTube and 2 more pages - Profile 1 - Microsoft\u200b Edge", "youtube"),
        ("lofi - YouTube et 2 pages de plus - Profil 1 – Microsoft\u200b Edge", "youtube"),
        ("(4) YouTube and 11 more pages - Personal - Microsoft\u200b Edge", "youtube"),
        ("The 3 best sites and 2 more pages - Personal - Microsoft\u200b Edge", None),
        ("(1) WhatsApp - Google Chrome", "whatsapp"),
        ("Amazon - Wikipedia - Google Chrome", "wikipedia"),
        ("weather - Google Search - Google Chrome", "google"),
        ("New Tab - Google Chrome", None),
        ("Google Chrome", None),
    ],
)
def test_a_site_writes_its_name_behind_that_of_the_page(title: str, site: str | None) -> None:
    found = site_of(title)
    assert (found.id if found else None) == site


def test_only_browsers_show_websites() -> None:
    assert is_browser(Window(1, "", "chrome")) and is_browser(Window(1, "", "msedge.exe"))
    assert not is_browser(Window(1, "YouTube", "notepad"))
