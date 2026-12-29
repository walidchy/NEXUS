"""Questions about the user's day: “any new mail?”, “j'ai quoi demain ?”, “wach ghadi tsob chta f Rabat?”

Each is read only when it is all that is said: the thing it is about, the words around such a question, a day, and at the
end a name. A sentence with anything else in it is more than a question, and is for a model.
"""

import contextlib
import functools
import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from typing import Literal, NamedTuple

from nexus.domain.language import when
from nexus.domain.language.text import Word, find_phrase, keys, words
from nexus.domain.language.verbs import bones


def _set(text: str) -> frozenset[str]:
    return frozenset(keys(text))


class Asked(NamedTuple):
    # “letter” is one of the e-mails that were just named: `name` is its place among them, or who wrote it.
    about: Literal["mail", "agenda", "weather", "letter"]
    # “today”, “tomorrow”, “week”, “weekend”, “next”, or the number of a weekday. Empty when no day was named.
    day: str = ""
    # Whose mail, or the weather of which city.
    name: str = ""
    # “The last e-mail”: one of them, and not the new ones.
    last: bool = False


# -- the days ---------------------------------------------------------------------------------

_TODAY = _set("today tonight lyoum lyouma lioum lyoma")
_TOMORROW = _set("tomorrow demain ghedda ghda gheda ghdda")
_AFTER = "day after tomorrow"
_PHRASES = tuple(
    (keys(phrase), day)
    for day, phrases in (
        (_AFTER, ("the day after tomorrow", _AFTER, "après-demain", "après demain", "b3d ghedda", "men b3d ghedda")),
        ("today", ("aujourd'hui", "ce soir", "ce matin", "this morning", "this evening", "this afternoon", "had nhar")),
        (
            "today",
            ("mn daba yl", "mn daba llil", "mn daba lil", "men daba l lil", "d'ici ce soir", "between now and tonight"),
        ),
        ("week", ("this week", "the week", "coming week", "next days", "next few days", "coming days", "next 7 days")),
        (
            "next week",
            ("next week", "the week after", "la semaine prochaine", "semaine prochaine", "simana jaya", "simana ljaya"),
        ),
        ("next week", ("simana majya", "simana lmajya", "asbo3 jay", "asbo3 ljay", "asbo3 tali", "asbo3 lmajy")),
        (
            "next month",
            ("next month", "the next month", "mois prochain", "le mois prochain", "chhar jay", "chhar ljay"),
        ),
        ("month", ("this month", "the month", "ce mois", "ce mois-ci", "le mois", "had chhar")),
        (
            "week",
            ("cette semaine", "la semaine", "prochains jours", "had simana", "had ssimana", "simana", "had liyam"),
        ),
        ("week", ("had asbo3", "asbo3")),
        ("weekend", ("this weekend", "the weekend", "ce week-end", "le week-end", "weekend", "week-end")),
    )
    for phrase in phrases
)
WEEKDAYS = {
    **{word: str(days[0]) for word, days in when.DAY_NAMES.items() if len(days) == 1},
    **{"ltlat": "1", "ljem3a": "4", "ljm3a": "4", "ssebt": "5", "sebt": "5", "l7edd": "6", "l7dd": "6", "l7ad": "6"},
}
_PARTS = _set(
    "morning afternoon evening night matin apres-midi soir soiree nuit sba7 l3chiya 3chiya lil llil noon midi"
)


def _first_of_the_next(day: date) -> date:
    return (day.replace(day=1) + timedelta(days=32)).replace(day=1)


def named_day(said: str, today: date) -> tuple[date, date] | None:
    """The first and the last day of what was named: “tomorrow”, “week”, “next week”, “month”, “friday”, “2026-12-31”."""
    with contextlib.suppress(ValueError):
        return (written := date.fromisoformat(said.strip())), written
    said = " ".join(keys(said.strip().casefold().removeprefix("this ")))
    if said in {"next week", "semaine prochaine", "la semaine prochaine"}:
        monday = today + timedelta(days=7 - today.weekday())
        return monday, monday + timedelta(days=6)
    if said in {"month", "mois", "ce mois", "next month", "mois prochain"}:
        first = today if "next" not in said and "prochain" not in said else _first_of_the_next(today)
        return first, _first_of_the_next(first) - timedelta(days=1)
    said = said.removeprefix("next ")
    if not said or said in _TODAY | {"aujourd hui"}:
        return today, today
    if said in _TOMORROW:
        return today + timedelta(days=1), today + timedelta(days=1)
    if said in {_AFTER, f"the {_AFTER}", "apres-demain", "apres demain"}:
        return today + timedelta(days=2), today + timedelta(days=2)
    if said in {"week", "semaine", "simana"}:
        return today, today + timedelta(days=6)
    if said in {"weekend", "week-end"}:
        # Saturday and Sunday, or what is left of them.
        first = today if today.weekday() == 6 else today + timedelta(days=5 - today.weekday())
        return first, today + timedelta(days=6 - today.weekday())
    number = said if said in {*"0123456"} else WEEKDAYS.get(said)
    if number is None:
        return None
    day = today + timedelta(days=(int(number) - today.weekday()) % 7)
    return day, day


# -- what is asked about ------------------------------------------------------------------------

_MAIL = _set(
    "mail mails email emails e-mail e-mails emailed inbox mailbox courriel courriels limayl limaylat"
    " lmail lmails lemail lemails"
    # As it is spelled out of Arabic letters: « الإيميل », « الميلات ».
    " iimil iimilat iimayl iimaylat aimil aimilat mayl maylat mil mils milat lmil lmilat"
)
_AGENDA = _set(
    "calendar agenda schedule planning appointment appointments meeting meetings event events calendrier rendez-vous rdv"
    " rdvs rondifou rondifoyat reunion reunions programme barnamaj lbarnamaj maw3id mawa3id lmawa3id mou3d lmou3d"
    " ajenda lajenda ajanda lajanda ijtima3 lijtima3"
)
_WEATHER = _set("weather forecast forecasts meteo jaw ljaw jo ljo ljow ta9s lta9s tta9s t9s lt9s")
_RAIN = _set(
    "rain raining rainy snow snowing sunny cloudy windy umbrella hot cold warm pluie pleuvoir pleut pleuvra neige neiger"
    " neigera soleil parapluie froid chaud vent chta chtta berd lberd skhoun skhouna chmech chems lmdal mdal mdalla lmdalla"
    " bared barda ri7 chtwa mdla lmdla"
)
# “What is rain?” is no question about today. “Is it raining?” and “do I need an umbrella?” are.
_IT_RAINS = _set("will going it need take bring il va ca wach ghadi ghada tsob katsob khassni nhezz nddi")
_DEGREES = _set("temperature degrees degres degre 7arara 7rara l7arara l7rara daraja drja")
_OUTSIDE = _set("outside dehors exterieur brra berra")

# Words that say that something is asked, and nothing of what.
_AROUND = _set(
    "a an the me i you we us is are am was there some do does did have has had got get be been going will would should can"
    " could what what's whats which how how's hows when who whose tell show give check see look at in on for to of about and"
    " if anyone anybody someone"
    " it its it's s up now please like need needs know want let let's lets here"
    " le la les l un une des du de d ce cette cet me m j je ai tu t as est es sont suis y il ils elle on nous a-t-il se"
    " est-ce que qu qu'il quel quelle quels quelles quoi quand comment combien c'est c ca fait faire va vais fait-il y-a-t-il"
    " dis moi montre montre-moi donne donne-moi affiche verifie regarde voir dans sur pour avec et stp svp a ici"
    " wach ach chno chnou achno kifach ki kidayr kidayra dayr dayra ghadi ghada ghadya ghaykoun ghatkoun ykoun ikoun tkoun"
    " kayn kayna kaynin imta fo9ach b dyal dial men mn ana hiya howa"
    " 3ndna f fi had hadchi chi chouf chof goul werri werrini 3tini 3la m3a liya 3afak daba w wa o hna"
)
# Whose it is, or that it is new: without one of these, “what is an e-mail?” asks something else.
_OF_THE_USER = _set(
    "my mine any new unread last latest recent recently received receive arrived inbox mailbox read check show list i"
    " mon ma mes j j'ai nouveau nouveaux nouvel nouvelle nouvelles non lu lus dernier derniers derniere dernieres recu recus"
    " lis lire verifie montre montre-moi reception affiche"
    " emailed anyone anybody kayn"
    " dyali diali 3ndi jdid jdad jani jaw wsel wselni 9ra chouf chof werrini sift siftli akhir akhr jawni jatni wselli"
    " wslat wslatni wslouni jdida"
)
_OF_MAIL = _OF_THE_USER | _set(
    "come came arrive box from by wrote written write sent today's boite ecrit ecrits envoye consulte recent recents recois"
    " unopened jdida akher lekher lakher 9ri 9rali chkoun sifet sifetli siftat ktb kteb ktebli ktebat lu lue ch7al bezzaf"
    " 7aja haja anything something chose quelque back many"
)
_OF_AGENDA = _set(
    "my mine any anything something nothing planned plan plans next coming upcoming free busy day thing things else left i"
    " mon ma mes prevu prevue prevus prochain prochaine prochains libre occupe pris quelque chose journee autre"
    " dyali dyal diali 3ndi jay jaya jayin majy lmajy msali msalya mchghoul mchghoula 7aja haja lwel nhar nhari ba9i ba9a"
)
_OF_WEATHER = _set(
    "going expected expect chance bring take wear jacket coat high low temps ciel fera sera prendre besoin i my any"
    " risque possible beau mauvais ch7al tsob tsb katsob ktsb tti7 katti7 lbes nlbes jaket 7tta daba nhar mn khassni"
    " 7ala lhala l7ala 7alat nhezz nhez nddi ndi m3aya"
)
# “Who wrote to me?” and « شكون صيفط ليا » mean the mailbox.
_WHO = _set("who anyone anybody somebody someone qui chkoun")
_WROTE_ME = _set(
    "wrote written write emailed answered answer replied reply ecrit repondu ktb kteb ktebli ktebat sift siftli sifet"
    " sifetli siftat jawbni jawbatni jawb"
)
_TO_ME = _set("me m liya ktebli siftli sifetli jawbni jawbatni")
_ANSWER = _set("answer answers reply replies reponse reponses jwab ljawab")
_SENT = _set("send sent envoye answer answered reply replied repondu jawb jawbni jawbatni jaweb")
_HOW_TO = _set("comment kifach kifah kifash")
_HOW_DO = {("how", word) for word in ("do", "to", "can", "could", "should", "does")}
_BEGINS_A_QUESTION = _set("did has have who any anyone anybody is qui est-ce est-ce-que wach chkoun")
_WRITES = _set(
    "send write email mail reply answer envoie envoyer ecris ecrire reponds repond repondre sift sifet kteb ktb jawb jaweb"
)
_IN_IT = _set("in on f fi dans sur")
_LAST = _set("last latest dernier derniere akhir akher akhr lekher lakher")
_ONE = _set("mail email e-mail courriel limayl lmail lemail iimil iimayl aimil mayl mil lmil")
_NEXT = _set("next prochain prochaine jay jaya majy lmajy")
# “What do I have tomorrow?”, « j'ai quoi demain ? », “chno 3ndi ghedda?”, and whether there is time for something else.
_HAVE = _set("have got ai 3ndi planned prevu ba9i")
_WHAT = _set("what what's whats anything something quoi qu que quelque chno chnou achno ach 7aja haja")
_FREE = _set("free busy libre occupe pris msali msalya mchghoul mchghoula plans")
_ON = keys("what's on")
# The weather, in words that mean something else when they stand alone.
_WEATHER_IS = tuple(
    keys(phrase)
    for phrase in (
        "quel temps",
        "le temps qu'il",
        "il fait combien",
        "combien il fait",
        "fait-il combien",
        "quel temps il",
    )
)

# How a sentence begins that tells something, and the words that make a question of it all the same.
_TELLING = tuple(
    keys(phrase)
    for phrase in (
        *("i have", "i've", "i got", "we have", "we've", "it's", "it is", "there is", "there's", "there are"),
        *("j'ai", "on a", "nous avons", "il y a", "il fait", "il pleut", "il neige", "il va", "c'est", "3ndi", "3ndna"),
        *("rah", "raha", "had lyoum", "lyoum 3ndi", "ghedda 3ndi"),
    )
)
_ASKING = _set(
    "what any anything which how when who quoi quel quelle quels quelles combien quand wach ach chno chi 7aja imta"
)
_FROM = _set("from by de d mn men dyal")
_THERE = _set("in at for a au aux en de d f fi dyal")
_ARTICLES = _set("the my le la l mon ma 3nd 3end 3and chi")
_AND = _set("and et w o also puis")
_SIGNS = frozenset({",", ".", "!", "?", ":", ";"})

VOCABULARY = (
    _TODAY | _TOMORROW | _PARTS | _MAIL | _AGENDA | _WEATHER | _RAIN | _DEGREES | _OUTSIDE | _AROUND
    | _OF_MAIL | _OF_AGENDA | _OF_WEATHER | _WHO | _WROTE_ME | _TO_ME | _SENT | frozenset(WEEKDAYS)
)  # fmt: skip
NOUNS = _MAIL | _AGENDA | _set("weather forecast meteo ta9s")

# What people call the cities of Morocco, by the name that the weather service knows them under.
_CITIES = {
    bones(written): city
    for city, names in {
        "Casablanca": "casablanca casa kaza ddar lbida darlbida bida",
        "Rabat": "rabat rbat rrbat",
        "Marrakesh": "marrakech marrakesh merrakch mrrakch mrakch",
        "Fes": "fes fas",
        "Tangier": "tanger tangier tanja tnja",
        "Agadir": "agadir akadir",
        "Meknes": "meknes mknas meknas",
        "Oujda": "oujda wjda",
        "Kenitra": "kenitra kenitra l9nitra 9nitra",
        "Tetouan": "tetouan titouan ttwan tetwan",
        "Salé": "sale sla",
        "Essaouira": "essaouira ssouira souira swira sswira mogador",
        "Safi": "asfi",
        "El Jadida": "jadida ljdida jdida",
        "Beni Mellal": "mellal",
        "Nador": "nador nnador",
        "Laayoune": "laayoune l3youn 3youn",
    }.items()
    for written in names.split()
}


def city(said: str) -> str:
    """The name of a city as it is looked up. One that has no other name here stays as it was said."""
    found = [_CITIES[bones(key)] for key in keys(said) if bones(key) in _CITIES]
    return found[-1] if found else " ".join(said.split())


# -- what a few words mean right after such a question ----------------------------------------------

_ANOTHER = _AND | _set("what how about so then for on quoi pour sinon ila 3la bach alors donc c est a")
_I_AM_IN = _set(
    "i m am we are live in at it s is the city of je suis j habite on est a en c ville de ana 7na sakn sakna sakin f fi"
    " men hiya houwa mdina lmdina"
)
_POLITE = _set("please now stp svp s il te plait vous 3afak 3afek merci thanks daba")
# “No, never mind” is no city.
_NO_CITY = _set(
    "no nothing never nevermind mind cancel stop forget wait non rien laisse tomber annule attends lla la walo safi khalli"
    " bla blach 7bes ok okay yes oui iyeh"
)


class _Words:
    """Words of three languages. One of Darija counts however its vowels are written: `lwel`, `lowel`, `loul`, « الأول »."""

    def __init__(self, exact: str, darija: str = "") -> None:
        self._exact = _set(exact)
        self._darija = frozenset(bones(key) for key in keys(darija))

    def __contains__(self, key: str) -> bool:
        return key in self._exact or bones(key) in self._darija


_READ = _Words(
    "read lis lis-le lis-la lis-les lis-moi lis-le-moi lire open ouvre",
    "9ra 9rah 9raha 9rahom 9rahm 9ralia 9raliha 9ralih 7ell 7ella 7ello 7elha 7elhom",
)
# What it says, what he wants, what is in it.
_WROTE = _Words(
    "say says said write writes wrote want wants in inside contain contains dit ecrit veut dedans contient",
    "gal galet galo gallik kaygol kat9ol kay9ol ki9ol kt9ol kaygollik tay9ol taygol kteb ktebat ketbet ktebli bgha bghat baghi"
    " baghya kaybghi fih fiha fihom",
)
_PLACES = (
    ("1", _Words("first 1st newest premier premiere 1er 1ere", "lwel lwla loula awel")),
    ("2", _Words("second 2nd other deuxieme 2e 2eme autre", "tani tanya t2nni lakhor lokhra lakhra lokhor")),
    ("3", _Words("third 3rd troisieme 3e 3eme", "talet talta")),
    ("-1", _Words("last dernier derniere", "lekher lekhra akher akhir lekhir")),
    ("all", _Words("them both all tous toutes deux lis-les", "kolhom homa bjouj jouj jojhom 9rahom 9rahm 7elhom")),
)
_THAT_ONE = _Words(
    "it this that whole full entirely one ones e-mail e-mails email emails mail mails message messages letter the to me for of"
    " please out aloud loud what does did do he she they le la les l moi celui celle entier entierement tout en qu est-ce que"
    " il elle ils ce cet message courriel s te plait stp a",
    "liya li lia had hada hadi dak dik hadak hadik kaml kamla chno chnou achno ach wa wach lmail limayl lmsg 3afak 3afakom",
)


def _place(key: str) -> str:
    return next((place for place, words in _PLACES if key in words), "")


def goes_on(words: Sequence[Word], before: Asked, asked_for_a_city: bool = False) -> Asked | None:
    """What a few words mean right after a question about the day: “and tomorrow?”, “read the first one”, and “Rabat” when
    NEXUS has just asked for the city."""
    said = [word for word in words if word.key not in _SIGNS]
    if not 1 <= len(said) <= 9:
        return None
    if before.about == "mail":
        return _one_of_them(said)
    said = _in_one_spelling(said)
    day, left = _day(said)
    while left and left[-1].key in _POLITE:
        left = left[:-1]
    while left and left[0].key in _ANOTHER:
        left = left[1:]
    if not left:
        return before._replace(day=day) if day else None
    while left and left[0].key in _I_AM_IN:
        left = left[1:]
    if before.about != "weather" or not 1 <= len(left) <= 3 or {word.key for word in left} & (_AROUND | _NO_CITY):
        return None
    known = any(bones(word.key) in _CITIES for word in left)
    if not (known or asked_for_a_city):
        return None
    return Asked("weather", day or before.day or "today", city(" ".join(word.text for word in left)))


def _one_of_them(said: list[Word]) -> Asked | None:
    """“Read it”, “lis le premier”, “what does the second one say?”, “9ra liya dyal Ahmed”, “and Ahmed's?”."""
    said = _without_the_and(said)
    name, rest = _name(said, _FROM, _MAIL)
    if said[0].key in _FROM and 1 < len(said) <= 5:
        name, rest = " ".join(word.text for word in said[1:]), ["one"]
    if not name and len(rest) > 1 and rest[-1] == "s" and said[-2].text[:1].isupper() and not _of_these(said[-2].key):
        name, rest = said[-2].text, [*rest[:-2], "one"]
    if not all(_of_these(key) or key in _ANOTHER for key in rest):
        return None
    named = [place for key in rest if (place := _place(key))]
    # “And the second one?” says enough. “It” alone does not.
    if not (named or name or any(key in _READ or key in _WROTE for key in rest)) or (name and not rest):
        return None
    return Asked("letter", name=name or (named[0] if named else "1"))


def _of_these(key: str) -> bool:
    return key in _READ or key in _WROTE or key in _THAT_ONE or bool(_place(key))


def _without_the_and(said: list[Word]) -> list[Word]:
    """« وديال أحمد »: Arabic writes “and” in one with the next word."""
    first = said[0]
    tied = first.key[1:] if first.key[:1] == "w" and not _of_these(first.key) else ""
    return [replace(first, key=tied), *said[1:]] if tied and (tied in _FROM or _of_these(tied)) else said


# Arabic writes a small word in one with the next: « فالميل », « وغدا ».
_TIED = frozenset("fwbld")


@functools.cache
def _spellings() -> dict[str, str]:
    """Every known word, by what is left of it when its vowels are written another way."""
    # « ميلادي » is a birthday, and has the letters of “emailed”.
    return {bones(word): word for word in sorted(VOCABULARY | _TODAY | _TOMORROW) if word != "emailed"}


def _in_one_spelling(words: Sequence[Word]) -> list[Word]:
    """`kain`, `kayen` and « كاين » are one word, and « الميل » is what others write `lmail`."""
    said = []
    for word in words:
        key = word.key
        if key == "app" and re.search("برنامج", word.text):
            key = "barnamaj"  # the programme of the day, and no program
        elif key not in VOCABULARY and len(key) > 2:
            tied = key[1:] if key[0] in _TIED and len(key) > 3 else ""
            key = _spellings().get(bones(key)) or (tied in VOCABULARY and tied) or _spellings().get(bones(tied), key)
        said.append(word if key == word.key else replace(word, key=key))
    return said


def questions(words: Sequence[Word]) -> list[Asked]:
    """One question, or two that “and” joins: “any new mail, and what's the weather tomorrow?”"""
    words = _in_one_spelling(words)
    if whole := read(words):
        return [whole]
    for index, word in enumerate(words):
        if word.key in _AND and (first := read(words[:index])) and (second := read(words[index + 1 :])):
            return [first, second]
    return []


def read(words: Sequence[Word]) -> Asked | None:
    """What a sentence asks of the day, when that is all it asks."""
    said = [word for word in words if word.key not in _SIGNS]
    if not 1 <= len(said) <= 18 or tells(words):
        return None
    day, said = _day(said)
    plain = [word.key for word in said]
    kept = set(plain)
    if kept & _MAIL or (kept & _WROTE_ME and kept & _TO_ME) or (kept & _ANSWER and kept & _FROM):
        return _mailbox(words, said, day)
    if kept & _AGENDA:
        there = kept & _WHAT and kept & _IN_IT
        if not kept <= _AGENDA | _AROUND | _OF_AGENDA | _PARTS or not (day or kept & _OF_AGENDA or there):
            return None
        return Asked("agenda", day or ("next" if kept & _NEXT else "today"))
    if (
        day
        and kept <= _AROUND | _OF_AGENDA | _PARTS
        and ((kept & _HAVE and kept & _WHAT) or kept & _FREE or find_phrase(plain, _ON) >= 0)
    ):
        return Asked("agenda", day)
    degrees = kept & _DEGREES and (kept & _OUTSIDE or day or kept >= {"drja", "7rara"})
    rains = kept & _RAIN and (day or kept & _IT_RAINS)
    if kept & _WEATHER or rains or degrees or any(find_phrase(plain, phrase) >= 0 for phrase in _WEATHER_IS):
        name, rest = _name(said, _THERE, _WEATHER | _RAIN | _OF_WEATHER | _DEGREES | _OUTSIDE)
        if not set(rest) <= _WEATHER | _RAIN | _DEGREES | _OUTSIDE | _AROUND | _OF_WEATHER | _PARTS:
            return None
        return Asked("weather", day or "today", city(name))
    return None


def _mailbox(words: Sequence[Word], said: list[Word], day: str) -> Asked | None:
    """A question about what came: “any new mail?”, “did Ahmed send me an e-mail?”, « شكون صيفط ليا »."""
    if not said:
        return None
    kept = {word.key for word in said}
    to_the_user = kept & _TO_ME and kept & (_WROTE_ME | _SENT)
    asked = any(word.key == "?" for word in words) or said[0].key in _BEGINS_A_QUESTION
    if said[0].key in _WRITES and not kept & _LAST and not (asked and to_the_user):
        return None  # “send an e-mail to Ahmed” is an order to write one
    if said[0].key in _HOW_TO or tuple(word.key for word in said[:2]) in _HOW_DO:
        return None  # “how do I send an e-mail?” wants to be told
    around = _MAIL | _AROUND | _OF_MAIL | _PARTS | _WHO | _ANSWER | (_SENT if to_the_user else frozenset())
    name, rest = _name(said, _FROM, _MAIL | _OF_MAIL)
    if not name and asked and to_the_user:
        name, rest = _name_within(said, around)
    if not set(rest) <= around:
        return None
    if not (name or (day == "today" or kept & _OF_THE_USER if kept & _MAIL else asked and kept & _WHO)):
        return None
    return Asked("mail", day, name, last=not name and bool(kept & _LAST and kept & _ONE))


def tells(words: Sequence[Word]) -> bool:
    """“It's hot today”, « j'ai une réunion demain »: somebody says how it is, and asks nothing."""
    keys_ = [word.key for word in words]
    begins = any(tuple(keys_[: len(phrase)]) == phrase for phrase in _TELLING)
    return begins and "?" not in keys_ and not set(keys_) & _ASKING


def names_a_day(text: str) -> bool:
    return bool(_day(_in_one_spelling(words(text)))[0])


def _day(said: list[Word]) -> tuple[str, list[Word]]:
    """The day that is named, and the words without it."""
    plain = [word.key for word in said]
    for phrase, day in _PHRASES:
        if (at := find_phrase(plain, phrase)) >= 0:
            return day, said[:at] + said[at + len(phrase) :]
    for index, key in enumerate(plain):
        day = "today" if key in _TODAY else "tomorrow" if key in _TOMORROW else WEEKDAYS.get(key, "")
        if day:
            return day, said[:index] + said[index + 1 :]
    return "", said


def _name_within(said: list[Word], known: frozenset[str]) -> tuple[str, list[str]]:
    """“Did Ahmed send me an e-mail?”: the words in the middle that are no part of the question are his name."""
    strange = [index for index, word in enumerate(said) if word.key not in known]
    if not strange or len(strange) > 3 or strange != list(range(strange[0], strange[-1] + 1)):
        return "", [word.key for word in said]
    return " ".join(said[index].text for index in strange), [word.key for word in said if word.key in known]


def _name(said: list[Word], before: frozenset[str], known: frozenset[str]) -> tuple[str, list[str]]:
    """The name at the end, behind the word that leads to it: “from Ahmed”, « à Rabat ». And the keys without it."""
    keys_ = [word.key for word in said]
    for index in range(len(said) - 1, 0, -1):
        behind = said[index + 1 :]
        if len(behind) > 1 and behind[0].key in _ARTICLES:
            behind = behind[1:]
        if keys_[index] in before and 1 <= len(behind) <= 4 and behind[0].key not in known | _AROUND | _PARTS:
            return " ".join(word.text for word in behind), keys_[:index]
    last = keys_[-1] if keys_ else ""
    if len(keys_) > 1 and before is _THERE and last not in known | _AROUND:
        # Arabic ties the small word to the name: `فمراكش`. And “weather Rabat” has none.
        for name in (last, last[1:] if last.startswith("f") else ""):
            if bones(name) in _CITIES:
                return name, keys_[:-1]
    return "", keys_
