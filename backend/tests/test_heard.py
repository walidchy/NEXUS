"""Numbers said as words, and orders that were heard badly."""

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.closest import closest
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.heard import as_meant, asks_for_a_name
from nexus.domain.language.names import SITE_NAMES, Named, service_names
from nexus.domain.language.numbers import with_digits
from nexus.domain.language.types import Kind


@pytest.mark.parametrize(
    ("said", "written"),
    [
        ("remind me in twenty minutes", "remind me in 20 minutes"),
        ("rappelle-moi dans dix minutes", "rappelle-moi dans 10 minutes"),
        ("rappelle-moi dans dix-minute", "rappelle-moi dans 10 minute"),
        ("dans quatre-vingt-dix minutes", "dans 90 minutes"),
        ("dans vingt et une minutes", "dans 21 minutes"),
        ("which process is using port three thousand?", "which process is using port 3000?"),
        ("quel programme utilise le port trois mille ?", "quel programme utilise le port 3000 ?"),
        ("check port fifty-four thirty-two", "check port 5432"),
        ("port five four three two", "port 5432"),
        ("port eighty eighty", "port 8080"),
        ("port cinq mille cent soixante-treize", "port 5173"),
        ("tous les jours à neuf heures", "tous les jours à 9 heures"),
        ("every day at eight thirty", "every day at 8:30"),
        ("when memory passes ninety percent for two minutes", "when memory passes 90 percent for 2 minutes"),
        # The hour, the way people say it in Darija and the way it is written.
        ("غدا مع الثالثة ونص", "غدا مع 3:30"),
        ("مع السابعة قل ربع", "مع 6:45"),
        ("مع الساعة التاسعة", "مع الساعة 9"),
        ("مع الثانية عشرة", "مع 12"),
        ("مع الحادية عشرة ونص", "مع 11:30"),
        ("f sa3a tlata", "f sa3a 3"),
        ("set the volume to fifty", "set the volume to 50"),
        ("turn the brightness down to twenty", "turn the brightness down to 20"),
        ("mets le son sur trente", "mets le son sur 30"),
    ],
)
def test_a_number_said_as_words_becomes_digits(said: str, written: str) -> None:
    assert with_digits(said) == written


@pytest.mark.parametrize(
    "said",
    [
        *("remember that chapter two is late", "crée un dossier brouillons", "open the one from Sara", "", "42"),
        *("قرا ليا الثالثة", "شحال فالساعة", "ch7al f sa3a", "f tlata"),
    ],
)
def test_other_numbers_keep_their_words(said: str) -> None:
    assert with_digits(said) == said


PROJECTS = [Named.of(Kind.PROJECT, "sentinel-ai", "Sentinel AI"), Named.of(Kind.PROJECT, "orbit", "Orbit")]
APPS = [Named.of(Kind.APP, name.lower(), name) for name in ("Google Chrome", "Firefox", "Spotify", "Microsoft Word")]


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("des Mardoker", "démarre Docker"),
        ("arrête 10", "arrête Redis"),
        ("vérifie que Post répond", "vérifie que PostgreSQL répond"),
        ("combien de mémoires restent il", "combien de mémoire reste-t-il"),
        ("open crone", "open Chrome"),
        ("start docket", "start Docker"),
        ("annual", "annule"),
        ("il fait beau aujourd'hui", None),
        ("tell me a joke", None),
        ("no", None),
    ],
)
def test_the_nearest_order_is_found_by_its_sound(heard: str, meant: str | None) -> None:
    assert closest(heard, PROJECTS, service_names().entries, APPS) == meant


async def test_a_guess_is_a_question_and_yes_carries_it_out(nexus: Nexus) -> None:
    asked = await nexus.operator.submit("des Mardoker")
    assert asked.plan is None
    assert asked.message["data"]["suggestion"] == "démarre Docker"
    accepted = await nexus.operator.submit("oui", asked.conversation)
    assert accepted.plan is not None
    assert accepted.plan["steps"][0]["tool"] == "service.start"
    # Starting a service still asks first: "yes" answered the question, not the permission.
    assert accepted.plan["steps"][0]["decision"] == "ask"
    await nexus.runner.cancel(accepted.plan["id"])
    await nexus.operator.wait()


async def test_yes_alone_means_nothing(nexus: Nexus) -> None:
    assert (await nexus.operator.submit("yes")).plan is None


async def test_a_guess_is_dropped_by_the_next_sentence(nexus: Nexus) -> None:
    asked = await nexus.operator.submit("des Mardoker")
    await nexus.operator.submit("bonjour", asked.conversation)
    assert (await nexus.operator.submit("oui", asked.conversation)).plan is None


@pytest.mark.parametrize(
    ("said", "verb", "program"),
    [
        ("close Chrome", "stop", "chrome"),
        ("ferme discord", "stop", "discord"),
        ("sedd Chrome", "stop", "chrome"),
        ("is Chrome open?", "check", "chrome"),
        ("est-ce que node tourne ?", "check", "node"),
        ("wach node khddam", "check", "node"),
    ],
)
def test_a_running_program_is_named_without_a_catalogue(nexus: Nexus, said: str, verb: str, program: str) -> None:
    goal = Grammar(nexus.operator.catalogue()).read(said).goals[0]
    assert goal.verb == verb
    assert goal.target is not None
    assert (goal.target.kind, goal.target.id) == (Kind.PROCESS, program)


@pytest.mark.parametrize("said", ["what is open source?", "are you alive?", "is it going to be long?"])
def test_a_question_is_not_taken_for_a_program(nexus: Nexus, said: str) -> None:
    assert [goal.verb for goal in Grammar(nexus.operator.catalogue()).read(said).goals] == ["ask"]


async def test_nexus_says_whether_a_program_runs(nexus: Nexus) -> None:
    reply = await nexus.operator.submit("is surely-not-a-program running?")
    await nexus.operator.wait()
    assert reply.plan is not None
    last = nexus.conversations.messages(reply.conversation)[-1]
    assert last["text"] == "surely-not-a-program is not running."


HERE = (
    *(Named.of(Kind.PROJECT, one.casefold(), one) for one in ("NEXUS", "Athar")),
    *(
        Named.of(Kind.APP, one.casefold(), one, also)
        for one, also in (
            ("Google Chrome", ("chrome",)),
            ("Visual Studio Code", ("vs code", "code", "vs")),
            ("Spotify", ()),
            ("Word", ()),
            ("Docker Desktop", ()),
            ("Microsoft Teams", ("teams",)),
        )
    ),
    *SITE_NAMES,
)


def put_right(said: str, open_now: tuple[str, ...] = ()) -> str:
    return as_meant(said, HERE, lambda: open_now, "Rabat")


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        # What a real hearing made of ten voices with two accents.
        ("Close crow.", "Close Google Chrome."),
        ("Close spotted.", "Close Spotify."),
        ("Close you.", "Close YouTube."),
        ("Open you two.", "Open YouTube."),
        ("Launch crop.", "Launch Google Chrome."),
        ("Open Chat GP", "Open ChatGPT"),
        ("Open chat DP", "Open ChatGPT"),
        ("Open Clode.", "Open Claude."),
        ("Open cloud.", "Open Claude."),
        ("Open link.", "Open LinkedIn."),
        ("Open V S.", "Open Visual Studio Code."),
        ("Open team.", "Open Microsoft Teams."),
        ("Can you open crow, please?", "Can you open Google Chrome, please?"),
        ("Ouvre crome.", "Ouvre Google Chrome."),
        # The name was heard, and the verb before it was not.
        ("Lounge Chrome", "Launch Chrome"),
        ("op een TikTok.", "Open TikTok."),
        ("Clause YouTube.", "Close YouTube."),
        # A place.
        ("What's the weather in Robat?", "What's the weather in Rabat?"),
        ("What's the weather in Rubat tomorrow?", "What's the weather in Rabat tomorrow?"),
        ("Météo à Casablenca", "Météo à Casablanca"),
    ],
)
def test_a_name_that_was_heard_as_another_word_is_put_right(heard: str, meant: str) -> None:
    assert put_right(heard, ("Google Chrome", "Spotify")) == meant


@pytest.mark.parametrize(
    "said",
    [
        # Said right, or in full, or with something else that is known.
        *(
            "Open Docker.",
            "Open Docker Desktop.",
            "Open VS Code.",
            "Close YouTube.",
            "Open YouTube and play some music.",
        ),
        *("Open Athar.", "Open my downloads.", "Open iCloud.", "Launch Chrome.", "Open Google."),
        # Things of this world, and what people say to one another.
        *(
            "Close the door.",
            "Open your eyes.",
            "Close enough.",
            "Open up.",
            "Start again.",
            "Stop it.",
            "Stop talking.",
        ),
        *("Stop crying.", "Open minded.", "Ouvre vite.", "Ouvre la porte.", "Arrête de crier.", "Ferme ta bouche."),
        *("I like YouTube.", "He is on YouTube.", "No YouTube.", "About YouTube.", "Kill time.", "Show business."),
        *("Open exit.", "Open.", "Close.", ""),
        # Far too long to be an order like these.
        "Open the letter that came from the bank this morning and read it to me.",
        # Another town, a real one, is asked for by its name.
        *("What's the weather in Rennes?", "What's the weather in Oslo?", "What's the weather like in here?"),
        *("Quel temps fait-il à Grenoble ?", "What's the weather in London?", "What's the weather?"),
    ],
)
def test_a_sentence_that_means_what_it_says_is_left_alone(said: str) -> None:
    assert put_right(said, ("Google Chrome", "Spotify")) == said


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("Closing.", "Close it."),
        ("Closy.", "Close it."),
        ("closet", "close it"),
        ("Jarvis, closing.", "Jarvis, close it."),
        ("Can you closing, please?", "Can you close it, please?"),
        ("Opening.", "Open it."),
        ("Opni.", "Open it."),
        ("Posi.", "Pause it."),
        ("Posey.", "Pause it."),
        ("Playing.", "Play it."),
        ("Stoppy.", "Stop it."),
    ],
)
def test_two_short_words_that_were_written_as_one_are_two_again(heard: str, meant: str) -> None:
    """The last sound of “it” is not heard with a French accent, and “Close it” was passed over as talk in the room."""
    assert put_right(heard) == meant


@pytest.mark.parametrize(
    "said",
    [
        "Close.",
        "Stop.",
        "Play.",
        "Open.",
        "Closed.",
        "Stop playing.",
        "I'm closing.",
        "Please.",
        "Safi.",
        "Post.",
        "PC.",
    ],
)
def test_one_word_that_means_something_stays_one(said: str) -> None:
    assert put_right(said) == said


def test_only_what_is_open_is_closed_for_a_word_that_is_a_little_like_it() -> None:
    assert put_right("Close clone.", ("Google Chrome",)) == "Close Google Chrome."
    assert put_right("Close clone.") == "Close clone."


@pytest.mark.parametrize(
    ("said", "named"),
    [
        *(("close scroll", True), ("open tick up", True), ("ferme scrol", True), ("jarvis, close crow please", True)),
        *(("close the door", False), ("close enough", False), ("stop talking", False), ("stop", False)),
        *(("close friends", False), ("arrête de crier", False), ("i like it", False), ("open up", False)),
    ],
)
def test_what_is_closed_without_an_article_is_called_by_a_name(said: str, named: bool) -> None:
    assert asks_for_a_name(said) is named
