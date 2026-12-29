"""Questions about the user's day: “any new mail?”, “j'ai quoi demain ?”, “wach ghadi tsob chta f Rabat?”

Each is read only when it is all that is said: the thing it is about, the words around such a question, a day, and at the
end a name. A sentence with anything else in it is more than a question, and is for a model.
"""

import contextlib
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Literal, NamedTuple

from nexus.domain.language import when
from nexus.domain.language.text import Word, find_phrase, keys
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
        ("week", ("this week", "the week", "coming week", "next days", "next few days", "coming days", "next 7 days")),
        (
            "week",
            ("cette semaine", "la semaine", "prochains jours", "had simana", "had ssimana", "simana", "had liyam"),
        ),
        ("weekend", ("this weekend", "the weekend", "ce week-end", "le week-end", "weekend", "week-end")),
    )
    for phrase in phrases
)
_WEEKDAYS = {
    **{word: str(days[0]) for word, days in when.DAY_NAMES.items() if len(days) == 1},
    **{"ltlat": "1", "ljem3a": "4", "ljm3a": "4", "ssebt": "5", "sebt": "5", "l7edd": "6", "l7dd": "6", "l7ad": "6"},
}
_PARTS = _set(
    "morning afternoon evening night matin apres-midi soir soiree nuit sba7 l3chiya 3chiya lil llil noon midi"
)


def named_day(said: str, today: date) -> tuple[date, date] | None:
    """The first and the last day of what was named: “tomorrow”, “week”, “friday”, “4”, “2026-12-31”."""
    with contextlib.suppress(ValueError):
        return (written := date.fromisoformat(said.strip())), written
    said = " ".join(keys(said.strip().casefold().removeprefix("next ").removeprefix("this ")))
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
    number = said if said in {*"0123456"} else _WEEKDAYS.get(said)
    if number is None:
        return None
    day = today + timedelta(days=(int(number) - today.weekday()) % 7)
    return day, day


# -- what is asked about ------------------------------------------------------------------------

_MAIL = _set(
    "mail mails email emails e-mail e-mails emailed inbox mailbox courriel courriels limayl limaylat"
    " lmail lmails lemail lemails"
    " iimil iimilat iimayl iimaylat aimil aimilat mayl maylat"  # as it is spelled out of Arabic letters
)
_AGENDA = _set(
    "calendar agenda schedule planning appointment appointments meeting meetings event events calendrier rendez-vous rdv"
    " rdvs rondifou reunion reunions programme barnamaj lbarnamaj maw3id mawa3id lmawa3id"
)
_WEATHER = _set("weather forecast forecasts meteo jaw ljaw jo ljo ljow ta9s lta9s tta9s")
_RAIN = _set(
    "rain raining rainy snow snowing sunny cloudy windy umbrella hot cold warm pluie pleuvoir pleut pleuvra neige neiger"
    " neigera soleil parapluie froid chaud vent chta chtta berd lberd skhoun skhouna chmech chems lmdal mdal"
)
# “What is rain?” is no question about today. “Is it raining?” and “do I need an umbrella?” are.
_IT_RAINS = _set("will going it need take bring il va ca wach ghadi tsob katsob khassni")
_DEGREES = _set("temperature degrees degres degre 7arara 7rara l7arara l7rara daraja")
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
    " wach ach chno chnou achno kifach kidayr kidayra dayr dayra ghadi ghaykoun ykoun ikoun kayn kayna kaynin imta fo9ach"
    " 3ndna f fi had hadchi chi chouf chof goul werri werrini 3tini 3la m3a liya 3afak daba w wa o hna"
)
# Whose it is, or that it is new: without one of these, “what is an e-mail?” asks something else.
_OF_THE_USER = _set(
    "my mine any new unread last latest recent recently received receive arrived inbox mailbox read check show list i"
    " mon ma mes j j'ai nouveau nouveaux nouvel nouvelle nouvelles non lu lus dernier derniers derniere dernieres recu recus"
    " lis lire verifie montre montre-moi reception affiche"
    " emailed anyone anybody kayn"
    " dyali diali 3ndi jdid jdad jani jaw wsel wselni 9ra chouf chof werrini sift siftli akhir"
)
_OF_MAIL = _OF_THE_USER | _set(
    "come came arrive box from by wrote written write sent today's boite ecrit ecrits envoye consulte recent recents recois"
    " unopened jdida akher lekher lakher jawni wselli wslat 9ri 9rali chkoun sifet sifetli ktb kteb ktebli lu lue"
)
_OF_AGENDA = _set(
    "my mine any anything something nothing planned plan plans next coming upcoming free busy day thing things else left i"
    " mon ma mes prevu prevue prevus prochain prochaine prochains libre occupe pris quelque chose journee autre"
    " dyali dyal diali 3ndi jay jaya jayin majy lmajy msali msalya mchghoul mchghoula 7aja haja lwel nhar nhari"
)
_OF_WEATHER = _set(
    "going expected expect chance bring take wear jacket coat high low temps ciel fera sera prendre besoin i my any"
    " risque possible beau mauvais ch7al tsob tsb katsob ktsb tti7 katti7 lbes jaket 7tta daba nhar mn khassni"
)
_LAST = _set("last latest dernier derniere akhir akher lekher lakher")
_ONE = _set("mail email e-mail courriel limayl lmail lemail iimil iimayl aimil mayl")
_NEXT = _set("next prochain prochaine jay jaya majy lmajy")
# “What do I have tomorrow?”, « j'ai quoi demain ? », “chno 3ndi ghedda?”, and whether there is time for something else.
_HAVE = _set("have got ai 3ndi planned prevu")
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
_ARTICLES = _set("the my le la l mon ma")
_AND = _set("and et w o also puis")
_SIGNS = frozenset({",", ".", "!", "?", ":", ";"})

VOCABULARY = (
    _TODAY | _TOMORROW | _PARTS | _MAIL | _AGENDA | _WEATHER | _RAIN | _DEGREES | _OUTSIDE | _AROUND
    | _OF_MAIL | _OF_AGENDA | _OF_WEATHER | frozenset(_WEEKDAYS)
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
        "Agadir": "agadir",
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
_READ = _set(
    "read lis lis-le lis-la lis-moi lire open ouvre 9ra 9rah 9raha 9rali 9rahli 9rahliya 9ralia 7ell 7ella 7ello"
)
_WROTE = _set("say says said write writes wrote want wants dit ecrit veut gal galet kteb ktebat bgha bghat")
_PLACES = {
    word: str(place)
    for place, words in (
        (1, "first 1st newest premier premiere 1er 1ere lwel lwla lowel loula louwla louwel"),
        (2, "second 2nd deuxieme 2e 2eme tani ttani tanya ttanya"),
        (3, "third 3rd troisieme 3e 3eme talet ttalet talta ttalta"),
        (-1, "last dernier derniere lekher lekhra akher akhir"),
    )
    for word in keys(words)
}
_THAT_ONE = _set(
    "it this that whole all full entirely one e-mail email mail message letter the to me for please out aloud loud what does"
    " did do he she le la l les moi celui celle entier entierement tout en qu est-ce que il elle ce cet message courriel s"
    " te plait stp liya li lia had hada hadi dak dik kaml kamel kamla chno chnou achno ach a wa fih fiha lmail limayl 3afak"
)


def goes_on(words: Sequence[Word], before: Asked, asked_for_a_city: bool = False) -> Asked | None:
    """What a few words mean right after a question about the day: “and tomorrow?”, “read the first one”, and “Rabat” when
    NEXUS has just asked for the city."""
    said = [word for word in words if word.key not in _SIGNS]
    if not 1 <= len(said) <= 9:
        return None
    if before.about == "mail":
        return _one_of_them(said)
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
    """“Read it”, “lis le premier”, “what does the second one say?”, “9ra liya dyal Ahmed”."""
    name, rest = _name(said, _FROM, _MAIL | _READ | _WROTE)
    named = [_PLACES[key] for key in rest if key in _PLACES]
    if not set(rest) <= _READ | _WROTE | _THAT_ONE | frozenset(_PLACES) | _ANOTHER:
        return None
    # “And the second one?” says enough. “It” alone does not.
    if not (named or set(rest) & (_READ | _WROTE) or (name and rest)):
        return None
    return Asked("letter", name=name or (named[0] if named else "1"))


def questions(words: Sequence[Word]) -> list[Asked]:
    """One question, or two that “and” joins: “any new mail, and what's the weather tomorrow?”"""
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
    if kept & _MAIL:
        name, rest = _name(said, _FROM, _MAIL | _OF_MAIL)
        if not set(rest) <= _MAIL | _AROUND | _OF_MAIL | _PARTS or not (name or kept & _OF_THE_USER):
            return None
        return Asked("mail", day, name, last=not name and bool(kept & _LAST and kept & _ONE))
    if kept & _AGENDA:
        if not kept <= _AGENDA | _AROUND | _OF_AGENDA | _PARTS or not (day or kept & _OF_AGENDA):
            return None
        return Asked("agenda", day or ("next" if kept & _NEXT else "today"))
    if (
        day
        and kept <= _AROUND | _OF_AGENDA | _PARTS
        and ((kept & _HAVE and kept & _WHAT) or kept & _FREE or find_phrase(plain, _ON) >= 0)
    ):
        return Asked("agenda", day)
    degrees = kept & _DEGREES and (kept & _OUTSIDE or day)
    rains = kept & _RAIN and (day or kept & _IT_RAINS)
    if kept & _WEATHER or rains or degrees or any(find_phrase(plain, phrase) >= 0 for phrase in _WEATHER_IS):
        name, rest = _name(said, _THERE, _WEATHER | _RAIN | _OF_WEATHER | _DEGREES | _OUTSIDE)
        if not set(rest) <= _WEATHER | _RAIN | _DEGREES | _OUTSIDE | _AROUND | _OF_WEATHER | _PARTS:
            return None
        return Asked("weather", day or "today", city(name))
    return None


def tells(words: Sequence[Word]) -> bool:
    """“It's hot today”, « j'ai une réunion demain »: somebody says how it is, and asks nothing."""
    keys_ = [word.key for word in words]
    begins = any(tuple(keys_[: len(phrase)]) == phrase for phrase in _TELLING)
    return begins and "?" not in keys_ and not set(keys_) & _ASKING


def _day(said: list[Word]) -> tuple[str, list[Word]]:
    """The day that is named, and the words without it."""
    plain = [word.key for word in said]
    for phrase, day in _PHRASES:
        if (at := find_phrase(plain, phrase)) >= 0:
            return day, said[:at] + said[at + len(phrase) :]
    for index, key in enumerate(plain):
        day = "today" if key in _TODAY else "tomorrow" if key in _TOMORROW else _WEEKDAYS.get(key, "")
        if day:
            return day, said[:index] + said[index + 1 :]
    return "", said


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
