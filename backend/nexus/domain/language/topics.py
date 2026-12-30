"""What a sentence is about when it names no program and no project: the sound, the machine, the time, NEXUS itself.

People ask these in countless ways. Each topic is therefore a few sets of words that must come together, in any
order: a thing ("RAM", "mémoire") and what is asked of it ("consuming", "libre", "ch7al").
"""

import re
from collections.abc import Sequence
from typing import Literal, NamedTuple

from nexus.domain.language import lexicon as lex
from nexus.domain.language.frame import SMALL
from nexus.domain.language.text import find_phrase, keys


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


# -- the sound --------------------------------------------------------------------------------

_SOUND = _set(
    "volume sound audio son sons sout soute lsout l-sout vol speaker speakers haut-parleur haut-parleurs loudness"
    " music musique lmusique l-musique lmusic mosi9a lmosi9a l-mosi9a musi9a lmusi9a moussi9a"
)
_LOUDER = _set(
    "up increase increasing raise raising higher more boost augmente augmenter augmentez monte monter montez hausse pousse"
    " plus zid zidi zidli tle3 tella3 telle3 3elli 3alli 3li kbber kebber"
)
_QUIETER = _set(
    "down decrease decreasing lower lowering reduce reducing less baisse baisser baissez diminue diminuer reduis reduire"
    " moins n9es na99es n9ess ne99es hebbet hbet habbet nezzel"
)
_FULL = _set("max maximum full fond kaml kamel")
_SILENT = _set("mute muted silence silent silently off coupe couper coupez sekket skett tfi teffi 7eyyed 7bes sedd")
_SOUNDING = _set("unmute unmuted on remets remettre reactive reactiver retablis ch3el rejje3 rje3")
_UNMUTED = _set("unmute unmuted")
# These speak of the sound without naming it.
_ALONE = {
    "louder": 10.0,
    "turn it up": 10.0,
    "turn that up": 10.0,
    "turn it down": -10.0,
    "turn that down": -10.0,
    "unmute": None,
    "quieter": -10.0,
    "softer": -10.0,
    "plus fort": 10.0,
    "moins fort": -10.0,
    "mute the computer": 0.0,
    "mute the pc": 0.0,
    "mute my computer": 0.0,
    "mute my pc": 0.0,
}
# The words of these, which nothing else in the grammar has a use for.
LOUDNESS = _set("louder quieter softer fort")
# Only when it is all that is said: "mute the microphone" is about something else.
_MUTED = (["mute"], ["mute", "it"], ["mute", "that"])
_STOPPED = _set("7bes hbes tfi teffi sedd sed eteins eteindre ferme off cut close coupe couper")
_MUSIC = _set("music musique lmusique l-musique lmusic mosi9a lmosi9a l-mosi9a musi9a lmusi9a moussi9a")
_A_BIT = _set("bit little slightly peu legerement chwiya chwia chwya")
_A_LOT = _set("lot much way beaucoup bezzaf bzaf bzzaf")


class Volume(NamedTuple):
    action: Literal["set", "change", "mute", "unmute"]
    amount: float = 0.0


def volume(said: Sequence[str]) -> Volume | None:
    """`turn it up a bit`, `mets le son à 50`, `n9es sout`: how the loudness of the computer should change."""
    words = set(said)
    alone = next((phrase for phrase in _ALONE if find_phrase(said, keys(phrase)) >= 0), None)
    if alone is None and [key for key in said if key not in lex.FILLER and key not in {",", ".", "!"}] in _MUTED:
        alone = "mute"
    if not words & _SOUND and alone is None:
        return None
    number = next((float(match.group(1)) for key in said if (match := re.fullmatch(r"(\d{1,3})%?", key))), None)
    if alone == "unmute" or (_sounds_again(said) and not words & (_LOUDER | _QUIETER) and number is None):
        return Volume("unmute")
    step = 5.0 if words & _A_BIT else 25.0 if words & _A_LOT else 10.0
    by = "by" in words or "de" in words or "b" in words
    louder = bool(words & _LOUDER) or alone in {"louder", "plus fort"}
    quieter = bool(words & _QUIETER) or alone in {"quieter", "softer", "moins fort"}
    if number is not None and not (by and louder != quieter):
        return Volume("set", min(number, 100.0))
    if words & _FULL:
        return Volume("set", 100.0)
    if louder != quieter:
        return Volume("change", (number if number is not None else step) * (1 if louder else -1))
    if words & _STOPPED and words & _SOUND <= _MUSIC:
        # `7bes l-musique` stops what plays. The sound of the computer stays as it is.
        return None
    if words & _SILENT or (alone or "").startswith("mute"):
        return Volume("mute")
    return None


def _sounds_again(said: Sequence[str]) -> bool:
    """“Turn the music on” and “turn on the sound”. In “play some music on Spotify”, “on” says where."""
    words = [key for key in said if key not in {",", ".", "!"}]
    if set(words) & _MUSIC and not set(words) & (_SOUND - _MUSIC) and not set(words) & _UNMUTED:
        return False  # “Put on some music”, “turn the music on”: something is to be played.
    if set(words) & (_SOUNDING - {"on"}):
        return True
    at = words.index("on") if "on" in words else -1
    return at >= 0 and (all(key in lex.FILLER for key in words[at + 1 :]) or (at > 0 and words[at - 1] in _SWITCHED))


_SWITCHED = _set("turn switch put")

# -- what plays right now ---------------------------------------------------------------------

_PLAYING = lex.MUSIC_WORDS | _set("video clip playback lecture film movie podcast it la l lvideo") | _MUSIC
# “Turn off the music”, `tfi l-musique`: what plays is stopped, and the sound of the computer stays as it is.
_OFF = _set("off tfi teffi sedd sed eteins eteindre ferme cut close")
_TURNED_OFF = _OFF - _set("sedd sed ferme close")
_PAUSE = _set(
    "pause stop halt 7bes wqef w9ef we9ef wa9ef we99ef wa99ef weqqef weqef waqef hbes arrete arreter stoppe coupe"
)
_RESUME = _set("resume continue unpause reprends reprendre kemmel zid")
_NEXT = _set("next skip suivant suivante suivez passe tali jay douz dewwez dawez dewez fewwet")
# `l video li mn b3d`: the one that comes after.
_AFTER_IT = (
    ("li", "mn", "b3d"),
    ("li", "men", "b3d"),
    ("li", "mn", "be3d"),
    ("li", "mora"),
    ("li", "morah"),
    ("li", "jaya"),
)
_PREVIOUS = _set("previous precedent precedente before li9bel")

Media = Literal["pause", "resume", "next", "previous"]


_PLAYS = _set("play put on joue mets")


def next_one(said: Sequence[str]) -> bool:
    """“Next”, “play the next one”, `li mn b3d` and nothing else, which means what plays when something was just played."""
    words = [key for key in said if key not in {",", ".", "!", "?"} | _PLAYS and key not in lex.FILLER - {"li"}]
    named = {
        key for key in words if key not in {"one", "it", "li", "mn", "men", "b3d", "be3d", "mora", "morah", "jaya"}
    }
    after = any(find_phrase(said, phrase) >= 0 for phrase in _AFTER_IT)
    # “Next to Me” is a song.
    return bool(words) and "to" not in said and ((bool(named) and named <= _NEXT) or (not named and after))


_AGAIN = _set("back again remets remettre remettez remet rejje3 reje3 rje3 rj3 3awed")
_TURNED_ON = _AGAIN | _set("on turn switch put ch3el cha3el allume allumer")


def music_on(said: Sequence[str]) -> Literal["on", "again"] | None:
    """“Turn the music on”, « remets la musique », and nothing besides: whoever says that wants to hear some."""
    words = {key for key in said if key not in {",", ".", "!", "?"}}
    if not words & _MUSIC or not words & _TURNED_ON or words & (_LOUDER | _QUIETER | _FULL):
        return None
    if words - _MUSIC - _TURNED_ON - lex.FILLER - lex.SOME:
        return None
    if words & _AGAIN:
        return "again"
    return "on" if "on" not in words or words & _SWITCHED else None


def media(said: Sequence[str]) -> Media | None:
    """`pause the music`, `chanson suivante`, `7bes l-musique`: short orders for whatever is playing."""
    words = {key for key in said if key not in {",", ".", "!", "?"}}
    plays = words & (_PLAYING - {"it", "la", "l"})
    if len(words) > 6:
        return None
    if plays and (words & _NEXT or any(find_phrase(said, phrase) >= 0 for phrase in _AFTER_IT)):
        return "next"
    if words & _PREVIOUS and plays:
        return "previous"
    if words & _RESUME and plays:
        return "resume"
    if words & _PAUSE and (plays or (words & {"pause"} and len(words) <= 3)):
        return "pause"
    # “Close the video” may be about a window.
    ends = (words & _OFF and words & _MUSIC) or (words & _TURNED_OFF and words & {"video", "lvideo"})
    return "pause" if ends and len(words) <= 5 else None


# -- the machine ------------------------------------------------------------------------------

_USED = _set(
    "use uses using used usage consume consumes consuming consumption consumed eat eats eating take takes taking hog hogs"
    " hogging occupy occupies occupying drain drains draining load loaded free left available remaining full high low much"
    " many most more percent percentage level status state health busy busiest heavy heaviest running size capacity amount"
    " utilise utilisent utilisation utilisee consomme consomment consommation bouffe bouffent mange mangent prend prennent"
    " occupe occupent libre libres reste restante disponible plein pleine sature charge niveau etat sante combien pourcentage"
    " plus lourd kayakol kayaklo katakol kaystahlek kaystehlek kaystakhdem wakel wakla 3amer 3amra khawi khawya ba9i ba9ya"
    " b9a ch7al chhal kidayr kidayra kifdayr kter"
)
_MINE = _set("my our the this mon ma mes notre ce cette dyali dyal lpc l-pc had")
_ASKED = _set(
    "what which who how why is are does do show check tell give see look much many whats hows"
    " quel quelle quels quelles qui quoi que comment combien pourquoi montre affiche donne verifie dis est"
    " chno achno ach chkoun chkon kifach 3lach wach werrini chouf chof 3tini kidayr kidayra ch7al chhal"
)
_SLOW = _set(
    "slow slowly slower lagging laggy lag lags freezing freezes frozen hangs hanging sluggish lent lente lents rame ramer"
    " lagge bloque plante t9il t9ila tqil m3ettel kaytla3 kayblocki 7abes"
)
# Whoever is asked about itself, and the words for the time it takes.
_YOU = _set("you your yourself u ur tu toi vous te es-tu etes-vous mets-tu prends-tu nta nti ntaya nexus jarvis")
_LONG = _set("long longtemps lente")
_TAKES = _set("take takes taking took need needs mets met mettez prends prend prenez")
_LATE = _set("kat3etel t3etel t3etelti kat3ettel m3ettel kathz")
_LINE = _set("wifi wi-fi internet connection network line connexion reseau ligne lwifi l-wifi lconnexion")
_OR = _set("or ou wla awla ola")
_COMPUTER = _set(
    "computer pc machine laptop windows system ordinateur ordi portable systeme lpc l-pc l-ordinateur bissi"
)

# What people say around that question, and what means nothing more in it.
ABOUT_ITS_PACE = (_YOU | _LONG | _TAKES | _LATE | _LINE | _OR | _SLOW | _ASKED | _MINE | _COMPUTER) | _set(
    "so too that it c ca es etes suis to me time answer answers answering reply respond si aussi tellement autant tant temps repondre"
    " reponds reponse hakka bezzaf bzf t9il jawab jawbni been always toujours dima"
)


def machine(said: Sequence[str]) -> str | None:
    """`what is consuming my RAM`, `il reste combien de batterie`: which reading of the machine answers this."""
    words = {key for key in said if key not in {"?", ".", "!", ","}}
    if words & _ASKED and words <= ABOUT_ITS_PACE | lex.FILLER:
        slow = words & _SLOW or (words & _LONG and words & _TAKES)
        if words & _LATE or (slow and words & _YOU and not words & _COMPUTER):
            return "nexus"  # “Why are you so slow?”
        if words & _LINE and words & _OR and words & _COMPUTER:
            return "nexus"  # “Is it my Wi-Fi or my computer?”
    if words & _SLOW and words & (_COMPUTER | _ASKED):
        return "slow"
    found = next(
        (
            reading
            for reading, names in lex.MACHINE.items()
            if any(find_phrase(said, keys(name)) >= 0 for name in names)
        ),
        None,
    )
    if found is None:
        return None
    if words & _USED:
        return found
    # "My battery?" asks for its level. "What is RAM?" asks what the word means.
    return found if words & _MINE and (words & _ASKED or len(words) <= 3) and found != "machine" else None


# -- its power --------------------------------------------------------------------------------

Power = Literal["shut down", "restart", "sleep", "lock", "cancel shut down"]
# The computer by the names people give it. None of them is ever the name of a program.
COMPUTER = (_COMPUTER - {"system", "systeme", "windows"}) | _set("computers pcs lbissi l-bissi lordi l-ordi")
# What the verbs for “stop” and “restart” do not say already.
_POWER: tuple[tuple[Power, tuple[str, ...]], ...] = (
    ("sleep", ("to sleep", "sleep", "suspend", "en veille", "n3es", "n3ess", "ne33es", "na3es", "n33es", "neyyes")),
    ("lock", ("lock", "verrouille", "verrouiller", "bloki", "9fel", "qfel")),
    ("restart", ("reboot", "redemarrer", "restarti", "ristarti")),
    ("shut down", ("shutdown", "power off", "power down", "eteindre", "arreter")),
)
_PUTS = _set("put mets met dir")
# A shut down that was set for later, taken back.
_STAYS_ON = tuple(
    keys(phrase)
    for phrase in (
        *("cancel the shut down", "cancel the shutdown", "cancel shut down", "cancel shutdown", "cancel the restart"),
        *(
            "stop the shut down",
            "stop the shutdown",
            "abort the shut down",
            "abort the shutdown",
            "keep the computer on",
        ),
        *("annule l'arret", "annule l'extinction", "annule le redemarrage", "laisse l'ordinateur allume"),
        *("khelli l-pc cha3el", "khelli l-pc khddam", "lghi l-arret"),
    )
)
_SCREEN = _set("screen ecran l-ecran lecran")


def power(said: Sequence[str]) -> Power | None:
    """`mets le pc en veille`, `9fel l-pc`, `cancel the shut down`: what to do with the computer, and nothing else."""
    words = [key for key in said if key not in {",", ".", "!", "?"}]
    if len(words) <= 9 and any(find_phrase(words, phrase) >= 0 for phrase in _STAYS_ON):
        return "cancel shut down"
    if words in (["lock"], ["verrouille"]):
        return "lock"
    machine = {index for index, key in enumerate(words) if key in COMPUTER}
    for action, phrases in _POWER:
        at, size = next(
            ((at, len(phrase)) for phrase in map(keys, phrases) if (at := find_phrase(words, phrase)) >= 0), (-1, 0)
        )
        named = machine or {index for index, key in enumerate(words) if action == "lock" and key in _SCREEN}
        if at >= 0 and named and _nothing_else(words, named | set(range(at, at + size))):
            return action
    return None


def the_computer(said: Sequence[str]) -> bool:
    """Whether these words name the computer and nothing besides."""
    words = [key for key in said if key not in {",", ".", "!", "?"}]
    machine = {index for index, key in enumerate(words) if key in COMPUTER}
    return bool(machine) and _nothing_else(words, machine)


def _nothing_else(words: Sequence[str], known: set[int]) -> bool:
    return all(index in known or key in SMALL | lex.FILLER | _PUTS for index, key in enumerate(words))


_TIME = tuple(
    keys(phrase)
    for phrase in (
        *(
            "what time",
            "the time",
            "current time",
            "tell me the time",
            "quelle heure",
            "l'heure",
            "il est quelle heure",
        ),
        *("ch7al f sa3a", "ch7al f ssa3a", "ch7al sa3a", "chhal f sa3a", "ch7al hadi f sa3a", "sa3a daba"),
    )
)
_DATE = tuple(
    keys(phrase)
    for phrase in (
        *("what day", "what date", "the date", "today's date", "date today", "quel jour", "quelle date", "la date"),
        *("on est le combien", "chmen nhar", "ch7al f chher", "chno lyoum", "ach mn nhar"),
    )
)


def moment(said: Sequence[str]) -> Literal["time", "date"] | None:
    """The time and the date, for short questions only: a longer one asks about something else."""
    size = sum(1 for key in said if key not in {"?", ".", "!", ",", "now", "please", "maintenant", "daba", "stp"})
    if size > 7:
        return None
    if any(find_phrase(said, phrase) >= 0 for phrase in _TIME):
        return "time"
    return "date" if any(find_phrase(said, phrase) >= 0 for phrase in _DATE) else None


# -- NEXUS itself -----------------------------------------------------------------------------

# The name of the model is not in the dictionary of the hearing model, which writes what it sounds like.
MODEL_NAMES = _set("qwen qwen3 quen quwen kwen queen quinn gwen kuen kouen koen quen3 qwuen kween qouen")
_MODEL = MODEL_NAMES | _set("llm model modele model's brain ai ia llama")
_ENGINE_USE = _set(
    "use using used uses run running work works working active activated on off connected installed ready loaded available"
    " enabled have got which what enable activate turn start stop disable are is"
    " utilise utiliser utilises marche fonctionne actif active installe installer connecte pret charge lance quel quelle"
    " khddam khdam khddama khdem mkhddem msta3mel katsta3mel katkhdem kaykhdem 3endek 3ndek wach chmen"
)
_MICROPHONE = _set("microphone mic micro micros l-micro lmicro")
_HEARS = tuple(
    keys(phrase)
    for phrase in (
        *("can you hear me", "do you hear me", "are you listening", "tu m'entends", "est-ce que tu m'entends"),
        *("katsme3ni", "wach katsme3ni", "sme3tini", "wach kat sme3ni"),
    )
)
_WHO = tuple(
    keys(phrase)
    for phrase in (
        *("who are you", "what are you", "what's your name", "what is your name", "who made you", "who created you"),
        *("qui es-tu", "tu es qui", "t'es qui", "comment tu t'appelles", "c'est quoi ton nom", "qui t'a cree"),
        *("chkoun nta", "chkon nta", "chno smitek", "chno smitk", "chkoun nti", "chkoun sayebk", "chkoun li sayebk"),
    )
)
_VERSION = tuple(
    keys(phrase) for phrase in ("which version", "what version", "your version", "quelle version", "chmen version")
)
_PRIVATE = tuple(
    keys(phrase)
    for phrase in (
        *("are you online", "are you offline", "is my data", "do you send my", "is this private", "do you record me"),
        *("mes donnees", "est-ce que tu m'enregistres", "tu envoies mes", "wach katsjel", "wach katsejjelni"),
    )
)

# Asked while it works: the answer is the plan that runs, read from the runner.
_DOING = tuple(
    keys(phrase)
    for phrase in (
        *("what are you doing", "what are you working on", "what are you up to", "are you busy", "are you working"),
        *("your status", "what's your status", "tu fais quoi", "que fais-tu", "qu'est-ce que tu fais", "tu en es ou"),
        *("ou en es-tu", "tu es occupe", "ach katdir", "chno katdir", "ach kadir", "chno kadir", "fin wsalti"),
        *("fen wsalti", "wach mchghoul", "wach khddam"),
    )
)

# -- what is on the screen --------------------------------------------------------------------

_LOOKS = _set(
    "read see look looking describe summarise summarize translate explain says written"
    " lis lire vois voir regarde regarder decris resume traduis explique ecrit"
    " 9ra 9ray t9ra kat9ra chof chouf tchouf katchouf fesser chre7 terjem lekhess mektoub mektouba"
)
_WHAT = _set("what whats what's quoi qu que chno chnou achno ach")
_ON_IT = _set("on sur a f fi")
_THE = _set("the my this mon ma l le cet ce notre had")


def looks_at_the_screen(said: Sequence[str]) -> bool:
    """`what's on my screen`, `résume ce qu'il y a à l'écran`, `chno kayn f l-ecran`: it takes a look to answer."""
    at = next((index for index, key in enumerate(said) if key in _SCREEN), None)
    if at is None or (said[at] == "screen" and (at == 0 or said[at - 1] not in _THE)):
        # “Explain how a touch screen works” is about screens, and not about this one.
        return False
    before = set(said[:at])
    return bool(before & _LOOKS or (before & _WHAT and before & _ON_IT))


_SCREEN_ON = tuple(
    keys(phrase)
    for phrase in (
        *("turn on screen reading", "let yourself read my screen", "you may read my screen", "start reading my screen"),
        *("active la lecture de l'ecran", "tu peux lire mon ecran", "ch3el 9rayt l-ecran", "n9der t9ra l-ecran"),
    )
)


def allows_the_screen(said: Sequence[str]) -> bool:
    """Whether the user turns the reading of the screen on, in so many words."""
    return len(said) <= 9 and any(find_phrase(said, phrase) >= 0 for phrase in _SCREEN_ON)


# What runs by itself, and what is done with one that exists. “How does an automation work?” is another question.
_ROUTINES = _set("automation automations automatisation automatisations routine routines l-automation l-automations")
_MANAGED = _set(
    "my list show turn off stop delete remove cancel pause disable enable create make add edit change"
    " mon ma mes liste montre supprime annule arrete desactive active cree fais ajoute modifie"
    " dyali dyawli dyawle werrini wrini tfi 7eyyed mse7 ch3el 7bes sayeb sawb dir zid beddel"
)
_NOT_THEM = _set(
    "how why comment pourquoi kifach 3lach explain explique"
    " folder file project note called named dossier fichier projet appele nomme smito smitou"
)


def automations(said: Sequence[str]) -> bool:
    """`list my automations`, `turn off the automation that opens YouTube`: they are looked at and changed in one place."""
    words = set(said)
    return bool(words & _ROUTINES and words & _MANAGED and not words & _NOT_THEM)


About = Literal["model", "microphone", "identity", "version", "privacy", "doing"]


def about(said: Sequence[str]) -> About | None:
    """Questions about NEXUS, answered from its real state and never from a model's idea of it."""
    words = set(said)
    for phrases, topic in (
        (_DOING, "doing"),  # before "what are you", which begins the same way
        (_WHO, "identity"),
        (_VERSION, "version"),
        (_PRIVATE, "privacy"),
        (_HEARS, "microphone"),
    ):
        if len(said) <= 9 and any(find_phrase(said, phrase) >= 0 for phrase in phrases):
            return topic  # type: ignore[return-value]
    if words & MODEL_NAMES and (words & _ENGINE_USE or len(words - {"?", "."}) <= 3):
        return "model"
    if (
        words & (_MODEL - {"ai", "ia"})
        and words & _ENGINE_USE
        and words & _set("you your tu ton nta dyalek language langue")
    ):
        return "model"
    if (
        words & {"ai", "ia"}
        and words & _set("use using utilises utilise connected active katsta3mel")
        and words & _set("you tu nta")
    ):
        return "model"
    if words & _MICROPHONE and words & _set(
        "is are on off work works working marche fonctionne khddam cha3el tafi mute muted"
    ):
        return "microphone"
    return None


# Every word of these lists, for the module that brings Darija to one spelling.
VOCABULARY = (
    _SOUND
    | _LOUDER
    | _QUIETER
    | _FULL
    | _SILENT
    | _SOUNDING
    | _A_BIT
    | _A_LOT
    | _USED
    | _MINE
    | _ASKED
    | _SLOW
    | _LATE
    | _COMPUTER
    | (_PLAYING | _PAUSE | _RESUME | _NEXT | _PREVIOUS)
    | (_MODEL | _ENGINE_USE | _MICROPHONE | _ROUTINES)
    | frozenset(
        key for phrases in (_TIME, _DATE, _HEARS, _WHO, _VERSION, _PRIVATE, _DOING) for p in phrases for key in p
    )
)
# The names of things among them, which a sentence in Arabic letters writes by their sound.
NOUNS = _SOUND | _COMPUTER | _MICROPHONE | frozenset({"version", "internet", "briefing", "journal", "erreur", "error"})
