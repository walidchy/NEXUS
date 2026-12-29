"""Which sentences ask about the day, in the three languages, and which only sound like it."""

from datetime import date

import pytest

from nexus.domain.language.grammar import Catalogue, Grammar
from nexus.domain.language.instant import plain
from nexus.domain.language.text import Word
from nexus.domain.language.today import Asked, city, goes_on, named_day
from nexus.domain.language.tokens import tokens_of
from nexus.domain.language.types import Verb

# A sentence, what is asked for and whose or when. Every one is read by the rules, at once and without a model.
MAIL = [
    *(("any new mail?", "new", None), ("Do I have any new emails?", "new", None), ("read my emails", "new", None)),
    *(
        ("check my inbox", "new", None),
        ("show me my emails", "new", None),
        ("what's in my inbox?", "new", None),
        ("who emailed me today", "today", None),
    ),
    *(("any mail from Ahmed Alami?", "new", "Ahmed Alami"), ("read the last email", "last", None)),
    *(("did I get an email from the university", "new", "university"), ("Jarvis, any new mail", "new", None)),
    *(("could you please check my email", "new", None), ("j'ai des nouveaux mails ?", "new", None)),
    *(("est-ce que j'ai reçu un mail de Sara", "new", "Sara"), ("lis mes mails", "new", None)),
    *(("le dernier mail", "last", None), ("wach 3ndi chi email jdid", "new", None)),
    *(("chouf liya les mails dyali", "new", None), ("wach jani chi email mn Ahmed", "new", "Ahmed")),
    *(("chno kayn f lmail", "new", None), ("واش عندي شي إيميل جديد", "new", None)),
    *(("شوف ليا الإيميلات ديالي", "new", None), ("وصلني شي ايميل اليوم", "today", None)),
]
AGENDA = [
    *(("what do I have tomorrow", "tomorrow"), ("what's on my calendar on friday?", "4"), ("what's on today", "today")),
    *(("am I free tomorrow afternoon?", "tomorrow"), ("do I have any meetings today", "today")),
    *(
        ("what are my plans for this weekend", "weekend"),
        ("show me my schedule for this week", "week"),
        ("show my calendar", "today"),
    ),
    *(("when is my next meeting", "next"), ("j'ai quoi demain ?", "tomorrow"), ("mon agenda", "today")),
    *(("qu'est-ce que j'ai aujourd'hui", "today"), ("est-ce que je suis libre demain", "tomorrow")),
    *(("c'est quand mon prochain rendez-vous", "next"), ("j'ai quoi après-demain ?", "day after tomorrow")),
    *(
        ("chno 3ndi ghedda", "tomorrow"),
        ("wach 3ndi chi rendez-vous lyoum", "today"),
        ("wach msali ghedda", "tomorrow"),
    ),
    *(("شنو عندي غدا", "tomorrow"), ("واش عندي شي رونديفو اليوم", "today")),
]
WEATHER = [
    *(
        ("what's the weather", None, "today"),
        ("will it rain tomorrow?", None, "tomorrow"),
        ("is it raining?", None, "today"),
    ),
    *(
        ("weather in Rabat", "Rabat", "today"),
        ("what's the weather like in New York this weekend", "New York", "weekend"),
    ),
    *(("do I need an umbrella today", None, "today"), ("how hot is it outside", None, "today")),
    *(("quel temps fait-il à Marrakech demain ?", "Marrakesh", "tomorrow"), ("il fait combien dehors", None, "today")),
    *(("est-ce qu'il va pleuvoir demain", None, "tomorrow"), ("météo demain à Casablanca", "Casablanca", "tomorrow")),
    *(("kifach ljaw lyoum f Casa", "Casablanca", "today"), ("wach ghadi tsob chta ghedda", None, "tomorrow")),
    *(("كيفاش الجو اليوم فالرباط", "Rabat", "today"), ("الطقس غدا فمراكش", "Marrakesh", "tomorrow")),
]
# They hold the same words and ask for something else, or for more.
OTHERS = [
    *(
        "send an email to Ahmed",
        "write a mail to my boss",
        "what is an email",
        "what is a calendar",
        "delete my emails",
    ),
    *("schedule a meeting with Ahmed tomorrow at 3", "what's the difference between email and mail", "what is rain"),
    *("what do I have to do to install python", "the weather app is broken", "how do I make an event in javascript"),
    *(
        "summarise the last mail from Ahmed and answer it",
        "what's the temperature of my cpu",
        "remind me of my meeting",
    ),
    *("what do I have to pay", "make a weather website", "envoie un mail à Sara", "sift email l Ahmed"),
    *(
        "find the function that sends the email",
        "why does my calendar component not render",
        "fetch the weather with an API",
        *("I have a meeting tomorrow", "J'ai une réunion demain matin.", "3ndi rdv ghedda", "It's hot today."),
        *("il fait chaud aujourd'hui", "il pleut à Rabat", "there's a new email", "عندي رونديفو غدا"),
    ),
]


@pytest.fixture(scope="module")
def grammar() -> Grammar:
    return Grammar(Catalogue())


@pytest.mark.parametrize(("said", "what", "who"), MAIL)
def test_what_came_by_mail_is_asked_in_many_ways(grammar: Grammar, said: str, what: str, who: str | None) -> None:
    reading = grammar.read(said)
    assert [(goal.verb, goal.text, goal.destination) for goal in reading.goals] == [(Verb.MAIL, what, who)]
    assert plain(grammar, reading), "it waits for no model"


@pytest.mark.parametrize(("said", "day"), AGENDA)
def test_what_is_planned_is_asked_in_many_ways(grammar: Grammar, said: str, day: str) -> None:
    reading = grammar.read(said)
    assert [(goal.verb, goal.text) for goal in reading.goals] == [(Verb.AGENDA, day)]
    assert plain(grammar, reading)


@pytest.mark.parametrize(("said", "place", "day"), WEATHER)
def test_the_weather_is_asked_in_many_ways(grammar: Grammar, said: str, place: str | None, day: str) -> None:
    reading = grammar.read(said)
    assert [(goal.verb, goal.text, goal.destination) for goal in reading.goals] == [(Verb.WEATHER, place, day)]
    assert plain(grammar, reading)


@pytest.mark.parametrize("said", OTHERS)
def test_what_asks_for_something_else_is_left_alone(grammar: Grammar, said: str) -> None:
    asked = {goal.verb for goal in grammar.read(said).goals}
    assert not asked & {Verb.MAIL, Verb.AGENDA, Verb.WEATHER}


@pytest.mark.parametrize(
    ("said", "asked"),
    [
        *(("J'ai une réunion demain ?", Verb.AGENDA), ("I have a meeting tomorrow?", Verb.AGENDA)),
        *(("3ndi chi rdv ghedda", Verb.AGENDA), ("عندي شي رونديفو غدا", Verb.AGENDA)),
        *(("il pleut à Rabat ?", Verb.WEATHER), ("it's raining?", Verb.WEATHER)),
    ],
)
def test_the_voice_that_goes_up_makes_a_question_of_it(grammar: Grammar, said: str, asked: Verb) -> None:
    assert [goal.verb for goal in grammar.read(said).goals] == [asked]


def test_two_questions_in_one_breath_are_two_answers(grammar: Grammar) -> None:
    reading = grammar.read("any new mail and what's the weather tomorrow")
    assert [goal.verb for goal in reading.goals] == [Verb.MAIL, Verb.WEATHER]
    assert plain(grammar, reading)


# -- days ---------------------------------------------------------------------------------------

MONDAY, SUNDAY = date(2026, 12, 28), date(2027, 1, 3)


@pytest.mark.parametrize(
    ("said", "today", "first", "last"),
    [
        *(("", MONDAY, "2026-12-28", "2026-12-28"), ("today", MONDAY, "2026-12-28", "2026-12-28")),
        *(("Tomorrow", MONDAY, "2026-12-29", "2026-12-29"), ("demain", MONDAY, "2026-12-29", "2026-12-29")),
        *(("aujourd'hui", MONDAY, "2026-12-28", "2026-12-28"), ("après-demain", MONDAY, "2026-12-30", "2026-12-30")),
        *(("friday", MONDAY, "2027-01-01", "2027-01-01"), ("next monday", MONDAY, "2026-12-28", "2026-12-28")),
        *(("4", MONDAY, "2027-01-01", "2027-01-01"), ("vendredi", MONDAY, "2027-01-01", "2027-01-01")),
        *(("week", MONDAY, "2026-12-28", "2027-01-03"), ("weekend", MONDAY, "2027-01-02", "2027-01-03")),
        *(("weekend", SUNDAY, "2027-01-03", "2027-01-03"), ("2027-02-14", MONDAY, "2027-02-14", "2027-02-14")),
    ],
)
def test_a_day_is_found_by_its_name(said: str, today: date, first: str, last: str) -> None:
    assert named_day(said, today) == (date.fromisoformat(first), date.fromisoformat(last))


def words(said: str) -> list[Word]:
    return list(tokens_of(said).words)


@pytest.mark.parametrize(
    ("said", "before", "meant"),
    [
        ("and tomorrow?", Asked("weather", "today", "Rabat"), Asked("weather", "tomorrow", "Rabat")),
        ("et vendredi ?", Asked("agenda", "today"), Asked("agenda", "4")),
        ("w ghedda?", Asked("agenda", "today"), Asked("agenda", "tomorrow")),
        ("what about the weekend?", Asked("weather", "today"), Asked("weather", "weekend")),
        ("and in Casa?", Asked("weather", "tomorrow", "Rabat"), Asked("weather", "tomorrow", "Casablanca")),
        ("w f Marrakech ghedda?", Asked("weather", "today", "Rabat"), Asked("weather", "tomorrow", "Marrakesh")),
        ("and in English?", Asked("weather", "today", "Rabat"), None),
        ("and in Casa?", Asked("agenda", "today"), None),
        ("thank you", Asked("weather", "today", "Rabat"), None),
        ("tomorrow I will call her", Asked("weather", "today", "Rabat"), None),
        ("read it", Asked("mail"), Asked("letter", name="1")),
        ("read the first one please", Asked("mail"), Asked("letter", name="1")),
        ("what does the second one say?", Asked("mail"), Asked("letter", name="2")),
        ("lis-moi le dernier", Asked("mail"), Asked("letter", name="-1")),
        ("qu'est-ce qu'il dit ?", Asked("mail"), Asked("letter", name="1")),
        ("9ra liya tani", Asked("mail"), Asked("letter", name="2")),
        ("read the one from Ahmed", Asked("mail"), Asked("letter", name="Ahmed")),
        ("and the second one?", Asked("mail"), Asked("letter", name="2")),
        ("and the one from Sara?", Asked("mail"), Asked("letter", name="Sara")),
        ("read my notes file", Asked("mail"), None),
        ("it", Asked("mail"), None),
        ("send it to Ahmed", Asked("mail"), None),
        ("I got it from Ahmed", Asked("mail"), None),
        ("and tomorrow?", Asked("mail"), None),
        ("tell him that Thursday is fine", Asked("mail"), None),
    ],
)
def test_a_few_words_go_on_with_the_question_before(said: str, before: Asked, meant: Asked | None) -> None:
    assert goes_on(words(said), before) == meant


@pytest.mark.parametrize("said", ["Rabat", "I'm in Rabat.", "je suis à Rabat", "ana f Rabat", "Rabat, 3afak"])
def test_the_city_that_was_asked_for(said: str) -> None:
    asked = Asked("weather", "today")
    assert goes_on(words(said), asked, asked_for_a_city=True) == Asked("weather", "today", "Rabat")


def test_any_city_is_one_when_it_was_asked_for() -> None:
    asked = Asked("weather", "tomorrow")
    assert goes_on(words("New York"), asked, asked_for_a_city=True) == Asked("weather", "tomorrow", "New York")
    assert goes_on(words("New York"), asked) is None
    for said in ("never mind", "no", "laisse tomber", "stop"):
        assert goes_on(words(said), asked, asked_for_a_city=True) is None


@pytest.mark.parametrize("said", ["someday", "2026-13-40", "the day my plan works"])
def test_what_is_no_day_is_none(said: str) -> None:
    assert named_day(said, MONDAY) is None


@pytest.mark.parametrize(
    ("said", "meant"),
    [("casa", "Casablanca"), ("fas", "Fes"), ("tanja", "Tangier"), ("كازا", "Casablanca"), ("Lyon", "Lyon"), ("", "")],
)
def test_the_cities_go_by_the_names_people_use(said: str, meant: str) -> None:
    from nexus.domain.language.tokens import tokens_of

    keys = " ".join(word.key for word in tokens_of(said).words) if said and not said.isascii() else said
    assert city(keys) == meant
