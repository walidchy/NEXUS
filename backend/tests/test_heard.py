"""Numbers said as words, and orders that were heard badly."""

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.language.closest import closest
from nexus.domain.language.grammar import Grammar
from nexus.domain.language.names import Named, service_names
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
