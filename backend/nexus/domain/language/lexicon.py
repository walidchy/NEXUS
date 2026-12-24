"""The words NEXUS knows without a model: English, French and Moroccan Darija in Latin letters."""

from collections.abc import Iterable

from nexus.domain.language.text import keys
from nexus.domain.language.types import Language, Verb

EN, FR, ARY = Language.ENGLISH, Language.FRENCH, Language.DARIJA

# Verbs in the imperative, the way people give an order. Longer phrases win over shorter ones.
VERBS: dict[Verb, dict[Language, tuple[str, ...]]] = {
    Verb.PREPARE: {
        EN: ("prepare", "set up", "setup", "get ready", "ready up", "spin up"),
        FR: ("prépare", "préparer", "mets en place", "mettre en place", "prépare-moi"),
        ARY: ("wejjed", "wjjed", "wejed", "wjed", "7edder", "hedder", "jehhez"),
    },
    Verb.CHECK: {
        EN: ("check", "verify", "make sure", "test if", "see if", "confirm"),
        FR: (
            "vérifie",
            "vérifier",
            "contrôle",
            "contrôler",
            "assure-toi",
            "regarde si",
            "teste si",
        ),
        ARY: (
            "chouf wach",
            "chof wach",
            "chouf",
            "chof",
            "t2ekked",
            "te2ekked",
            "verifi",
            "tfe99ed",
        ),
    },
    Verb.START: {
        EN: ("start", "run", "launch", "boot", "boot up", "turn on", "fire up", "bring up"),
        FR: ("démarre", "démarrer", "lance", "lancer", "exécute", "allume", "fais tourner"),
        ARY: ("khdem", "khedem", "demarri", "demari", "lanci", "ch3el", "cha3el", "kheddem"),
    },
    Verb.STOP: {
        EN: ("stop", "shut down", "turn off", "kill", "end", "quit", "terminate", "close", "exit"),
        FR: ("arrête", "arrêter", "coupe", "couper", "éteins", "stoppe", "termine", "tue", "ferme", "fermer", "quitte"),
        ARY: (
            "sedd",
            "seddi",
            "sed",
            "9fel",
            "7bes",
            "hbes",
            "we99ef",
            "wa99ef",
            "wa9ef",
            "weqqef",
            "tfi",
            "teffi",
            "arreti",
        ),
    },
    Verb.RESTART: {
        EN: ("restart", "reboot", "relaunch", "reload"),
        FR: ("redémarre", "redémarrer", "relance", "relancer"),
        ARY: ("3awed demarri", "3awed lanci", "3awed khdem", "3awed ch3el", "redemarri", "relanci"),
    },
    Verb.OPEN: {
        EN: ("open", "open up", "show me", "go to", "pull up"),
        FR: ("ouvre", "ouvrir", "ouvre-moi", "affiche", "va sur"),
        ARY: ("7ell", "7el", "hell", "fte7", "fta7", "ftah"),
    },
    Verb.FIND: {
        EN: ("find", "search for", "search", "look for", "locate", "where is", "where are"),
        FR: ("cherche", "chercher", "trouve", "trouver", "recherche", "où est", "où sont"),
        ARY: (
            "9elleb 3la",
            "9eleb 3la",
            "9leb 3la",
            "qelleb 3la",
            "9elleb",
            "fin kayn",
            "fin",
            "fayn",
        ),
    },
    Verb.LIST: {
        EN: ("list", "show all", "what are my", "which"),
        FR: ("liste", "lister", "quels sont mes", "montre-moi", "montre"),
        ARY: ("werrini", "warrini", "wrini", "chno homa"),
    },
    Verb.CREATE: {
        EN: ("create", "make a", "write a note", "write down", "note down", "take a note"),
        FR: ("crée", "créer", "écris une note", "prends note", "note"),
        ARY: ("sayeb", "sawb", "kteb", "creyi"),
    },
    Verb.MOVE: {
        EN: ("move",),
        FR: ("déplace", "déplacer"),
        ARY: ("7ewwel", "hewwel", "n9el", "nqel"),
    },
    Verb.DELETE: {
        EN: ("delete", "remove", "trash", "throw away"),
        FR: ("supprime", "supprimer", "efface", "effacer", "jette"),
        ARY: ("mse7", "mseh", "m7i", "7eyyed", "7iyed"),
    },
    Verb.ORGANISE: {
        EN: ("organise", "organize", "tidy up", "tidy", "clean up", "sort"),
        FR: ("range", "ranger", "organise", "organiser", "trie", "nettoie"),
        ARY: ("retteb", "retteb liya", "nedhem", "jme3"),
    },
    Verb.REMEMBER: {
        EN: ("remember that", "remember", "keep in mind that", "keep in mind", "note that"),
        FR: (
            "retiens que",
            "retiens",
            "souviens-toi que",
            "rappelle-toi que",
            "mémorise",
            "note que",
        ),
        ARY: ("3qel belli", "3qel bli", "3qel 3la", "3qel", "tfekker belli", "tfekker"),
    },
    Verb.FORGET: {
        EN: ("forget that", "forget about", "forget"),
        FR: ("oublie que", "oublie"),
        ARY: ("nsa belli", "nsa"),
    },
    Verb.RECALL: {
        EN: ("what do you know about", "what do you remember", "what do you know"),
        FR: ("que sais-tu sur", "que sais-tu de", "que sais-tu", "de quoi te souviens-tu"),
        ARY: ("chno 3refti 3la", "chno kate3ref 3la", "chno kat3ref 3la", "chno kat3ref"),
    },
    Verb.REVIEW: {
        EN: ("what did you do", "what have you done", "show the journal", "show me the journal"),
        FR: ("qu'as-tu fait", "qu'est-ce que tu as fait", "montre le journal", "ouvre le journal"),
        ARY: ("chno derti", "ach derti", "werrini l-journal", "werrini journal"),
    },
    Verb.REMIND: {
        EN: ("remind me", "set a reminder", "set a timer"),
        FR: ("rappelle-moi", "rappelle moi", "mets un rappel", "mets un minuteur"),
        ARY: ("fekkerni", "fekrni", "fakkerni"),
    },
    Verb.UNDO: {
        EN: ("undo that", "undo it", "undo", "put it back", "revert that"),
        FR: ("annule la dernière action", "défais ça", "défais", "reviens en arrière"),
        ARY: ("reje3 dakchi", "rejje3 dakchi", "reje3ha", "rejje3ha"),
    },
    Verb.REPEAT: {
        EN: ("do it again", "do that again", "again", "same again"),
        FR: ("refais-le", "refais ça", "encore une fois", "recommence"),
        ARY: ("3awedha", "3awed dakchi", "3awed nefs l7aja"),
    },
    Verb.CANCEL: {
        EN: ("cancel", "never mind", "stop that", "forget it", "abort"),
        FR: ("annule", "laisse tomber", "annuler"),
        ARY: ("khelli 3lik", "lla safi", "annuli", "bla matkemmel"),
    },
    Verb.EXPLAIN: {
        EN: (
            "explain the error",
            "explain this error",
            "what is this error",
            "what went wrong",
            "why did it fail",
        ),
        FR: (
            "explique l'erreur",
            "explique cette erreur",
            "c'est quoi cette erreur",
            "pourquoi ça a échoué",
        ),
        ARY: ("chre7 l-erreur", "chre7 liya l-erreur", "chno had l-erreur", "3lach ma khdemch"),
    },
    Verb.BRIEF: {
        EN: ("brief me", "give me a briefing", "daily briefing", "what's up today", "start my day"),
        FR: (
            "fais-moi un point",
            "fais le point",
            "briefing du jour",
            "quoi de neuf",
            "commence ma journée",
        ),
        ARY: ("3tini briefing", "chno jdid", "chno kayn lyoum", "bda nhari"),
    },
    Verb.HELP: {
        EN: ("help", "what can you do", "what can i say"),
        FR: ("aide", "que peux-tu faire", "qu'est-ce que tu sais faire"),
        ARY: ("chno t9der dir", "chno ta9der dir", "3awenni", "3aweni"),
    },
}

# Readings of the machine. `memory` alone is the RAM; what NEXUS remembers has its own verbs.
MACHINE: dict[str, tuple[str, ...]] = {
    "cpu": ("cpu", "processor", "processeur", "proc"),
    "memory": ("ram", "memory", "mémoire", "mémoire vive", "memoire"),
    "disk": ("disk", "disk space", "storage", "disque", "espace disque", "stockage"),
    "network": ("network", "bandwidth", "réseau", "connexion", "débit"),
    "battery": ("battery", "batterie", "charge", "batri"),
    "processes": ("processes", "programs", "processus", "programmes", "apps running"),
    "machine": (
        "machine",
        "computer",
        "pc",
        "laptop",
        "ordinateur",
        "ordi",
        "système",
        "system",
        "l-pc",
        "lpc",
        "pc dyali",
        "my machine",
        "ma machine",
    ),
}

# Openings that ask for a reading rather than an action.
REPORT_CUES: dict[Language, tuple[str, ...]] = {
    EN: (
        "how is",
        "how's",
        "how much",
        "how many",
        "what is using",
        "what's using",
        "what uses",
        "what is eating",
        "what's eating",
        "what is slowing",
        "why is my",
        "status",
        "show",
        "what's my",
    ),
    FR: (
        "comment va",
        "comment vont",
        "combien",
        "qu'est-ce qui utilise",
        "qu'est-ce qui consomme",
        "qu'est-ce qui ralentit",
        "pourquoi mon",
        "pourquoi ma",
        "quel est",
        "quelle est",
        "état",
        "donne-moi",
        "montre",
    ),
    ARY: ("ch7al", "chhal", "kidayr", "kidayra", "kif dayr", "kif dayra", "chkoun kayakol", "chno kayakol", "3lach"),
}

# Parts of a project people name without naming the project.
ROLES: dict[str, tuple[str, ...]] = {
    "backend": ("backend", "back-end", "back end", "api", "server", "serveur", "back", "l-backend", "bac-end"),
    "frontend": (
        "frontend",
        "front-end",
        "front end",
        "front",
        "interface",
        "ui",
        "web app",
        "client",
        "l-frontend",
    ),
    "worker": ("worker", "workers", "queue", "file d'attente", "job runner"),
    "tests": ("tests", "test suite", "unit tests", "tests unitaires", "les tests", "l-tests"),
    "database": ("database", "base de données", "db", "bdd", "la base", "base"),
}

SERVICES: dict[str, tuple[str, ...]] = {
    "postgresql": ("postgresql", "postgres", "postgre", "psql", "pg", "postgre sql", "post gres"),
    "mysql": ("mysql", "my sql", "mariadb", "maria db"),
    "redis": ("redis",),
    "mongodb": ("mongodb", "mongo", "mongo db"),
    "docker": ("docker", "docker desktop", "docker engine"),
    "ollama": ("ollama",),
}

SERVICE_LABELS = {
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "redis": "Redis",
    "mongodb": "MongoDB",
    "docker": "Docker",
    "ollama": "Ollama",
}

ENVIRONMENT = (
    "development environment",
    "dev environment",
    "environment",
    "workspace",
    "environnement de développement",
    "environnement de travail",
    "environnement",
    "setup",
    "env",
    "l-environnement",
    "espace de travail",
)

# "my project", "it": resolved to the project in the sentence, or the last one used.
THIS_PROJECT = (
    "my project",
    "the project",
    "this project",
    "project",
    "it",
    "that",
    "mon projet",
    "le projet",
    "ce projet",
    "projet",
    "l-projet",
    "lprojet",
    "le",
    "la",
    "projet dyali",
    "l-projet dyali",
    "had l-projet",
    "repo",
    "the repo",
    "le repo",
)

EVERYTHING = (
    "everything",
    "all of it",
    "everything you started",
    "what you started",
    "all",
    "tout",
    "tout ce que tu as démarré",
    "tout ce que tu as lancé",
    "kolchi",
    "kolxi",
    "ga3",
)

FOLDERS: dict[str, tuple[str, ...]] = {
    "downloads": ("downloads", "download folder", "téléchargements", "telechargements"),
    "documents": ("documents", "my documents", "mes documents"),
    "desktop": ("desktop", "bureau"),
    "pictures": ("pictures", "photos", "images"),
    "home": ("home folder", "home directory", "dossier personnel"),
}

# Words that carry no meaning for the action, in front of or after a name.
FILLER = frozenset(
    keys(
        "the a an my our your this please now also then for of in on with to from into is are me some up "
        "le la les l un une des du de d mon ma mes ton ta tes ce cette ces s'il te plaît stp pour sur dans "
        "avec aussi maintenant moi au aux en est si sont please thanks merci chokran "
        "dyal dyali dyalo dyalek dial diali l f fi b 3la m3a liya lia 3afak daba ta hta had dak wach khddam "
        "kheddama khdama khddama"
    )
)

POLITE = (
    "please",
    "could you",
    "can you",
    "would you",
    "i want you to",
    "i need you to",
    "i want to",
    "s'il te plaît",
    "stp",
    "peux-tu",
    "tu peux",
    "est-ce que tu peux",
    "je veux que tu",
    "je voudrais",
    "3afak",
    "wach ta9der",
    "wach t9der",
    "bghitek",
    "bghit",
)

JOINERS = frozenset({"and", "then", "et", "puis", "ensuite", "w", "ou", "o", "wa", "also"})
JOINER_PHRASES = tuple(
    keys(phrase)
    for phrase in (
        "and then",
        "after that",
        "et ensuite",
        "après ça",
        "mn b3d",
        "men be3d",
        "w mn b3d",
    )
)

WAKE_WORDS = ("nexus", "jarvis")

QUESTION_CUES: dict[Language, tuple[str, ...]] = {
    EN: ("what", "why", "how", "who", "when", "does", "do", "did", "explain", "tell me", "summarise", "summarize"),
    FR: (
        "que",
        "quoi",
        "pourquoi",
        "comment",
        "qui",
        "quand",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "explique",
        "résume",
        "dis-moi",
        "c'est quoi",
        "qu'est-ce",
    ),
    ARY: ("chno", "achno", "ach", "3lach", "kifach", "chkoun", "fo9ach", "chre7"),
}

# Small words that give a language away when the verbs do not.
HINTS: dict[Language, frozenset[str]] = {
    EN: frozenset(keys("the my is are and what of for with it please check open start every when")),
    FR: frozenset(keys("le la les mon ma mes est et quoi de du des pour avec tous chaque quand dans sur")),
    ARY: frozenset(keys("w dyal dyali liya wach chno ch7al 3la f had dak daba kol nhar fin 3afak belli ila mn")),
}


def phrases(table: dict[Language, tuple[str, ...]]) -> Iterable[tuple[tuple[str, ...], Language]]:
    for language, entries in table.items():
        for entry in entries:
            yield keys(entry), language


# Every opening, longest first, so "remember that" is read before "remember".
OPENINGS: tuple[tuple[tuple[str, ...], Verb, Language], ...] = tuple(
    sorted(
        ((phrase, verb, language) for verb, table in VERBS.items() for phrase, language in phrases(table)),
        key=lambda opening: -len(opening[0]),
    )
)
