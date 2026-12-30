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
        ARY: ("wejjed", "wjjed", "wejed", "wjed", "wajed", "wajjed", "7edder", "hedder", "jehhez"),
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
            "virifi",
            "firifi",
            "tfe99ed",
        ),
    },
    Verb.START: {
        EN: ("start", "run", "launch", "boot", "boot up", "turn on", "fire up", "bring up"),
        FR: ("démarre", "démarrer", "lance", "lancer", "exécute", "allume", "fais tourner"),
        ARY: (
            *("khdem", "khedem", "demarri", "demari", "dimari", "lanci", "lansi", "ch3el", "cha3el", "kheddem"),
            *("chghel", "cheghel", "chegghel"),
        ),
    },
    Verb.STOP: {
        EN: (
            *("stop", "shut down", "shut", "shut off", "turn off", "switch off", "kill", "end", "quit", "terminate"),
            *("close", "close down", "exit", "force close", "force quit", "force stop"),
        ),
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
        ARY: (
            *("3awed demarri", "3awed lanci", "3awed khdem", "3awed ch3el", "redemarri", "relanci"),
            *("ridimari", "rodimari", "redimari", "rilansi", "rolansi", "relansi"),
        ),
    },
    Verb.OPEN: {
        EN: (
            *("open", "open up", "show me", "show", "display", "view", "see", "access", "visit", "reveal"),
            *("go to", "go on", "go onto", "go into", "go over to", "go back to", "go", "head to", "head over to"),
            *(
                "navigate to",
                "browse to",
                "browse",
                "take me to",
                "bring me to",
                "bring me",
                "get me to",
                "get me",
                "get",
            ),
            *("give me", "pull up", "load up", "load", "put on", "use"),
        ),
        FR: (
            *("ouvre", "ouvrir", "ouvre-moi", "affiche", "afficher", "affiche-moi", "visite", "visiter", "consulte"),
            *("va sur", "vas sur", "va a", "va dans", "va", "aller sur", "aller a", "aller dans", "rends-toi sur"),
            *(
                "emmene-moi sur",
                "accede a",
                "acceder a",
                "donne-moi",
                "mets",
                "mets-moi",
                "mettre",
                "utilise",
                "utiliser",
                "voir",
            ),
        ),
        ARY: (
            *("7ell", "7el", "hell", "fte7", "fta7", "ftah", "sir l", "sir", "dkhel l", "dkhel", "dkhol l", "mchi l"),
            *("jib liya", "jib", "7ot liya", "7ot", "khdem b", "sta3mel", "dir liya", "dir", "ch3el liya"),
        ),
    },
    Verb.FIND: {
        EN: (
            *(
                "find",
                "find me",
                "look for",
                "looking for",
                "locate",
                "where is",
                "where are",
                "where's",
                "where did i put",
            ),
            *("which file talks about", "which file mentions", "which document talks about", "which document mentions"),
            *("which of my files talks about", "which of my files mentions", "which of my files talk about"),
        ),
        FR: (
            *("trouve", "trouver", "trouve-moi", "retrouve", "retrouver", "où est", "où sont", "où se trouve"),
            *("quel fichier parle de", "quel fichier parle du", "quel fichier parle des", "quel fichier contient"),
            *("quel document parle de", "quel document parle du", "quel document parle des", "dans quel fichier"),
        ),
        ARY: (
            *("fin kayn", "fin kayna", "fin", "fayn", "l9a liya", "l9a"),
            *("ina fichier fih", "chmen fichier fih", "ama fichier fih", "ina fichier kayhder 3la"),
        ),
    },
    Verb.SEARCH: {
        EN: (*("search for", "search", "search me", "do a search for", "make a search for", "look up", "google"),),
        FR: ("cherche", "chercher", "cherche-moi", "recherche", "rechercher", "fais une recherche sur", "googlise"),
        ARY: (
            *("9elleb 3la", "9eleb 3la", "9leb 3la", "qelleb 3la", "9elleb liya 3la", "9elleb", "9elleb liya"),
            *(
                f"{verb}{how}"
                for verb in ("serchi", "searchi", "sercher", "b7et")
                for how in (" liya 3la", " 3la", " liya", "")
            ),
        ),
    },
    Verb.PLAY: {
        EN: (
            "play",
            "play me",
            "play us",
            "listen to",
            "let me hear",
            "let's hear",
            "let's listen to",
            "watch",
            "stream",
        ),
        FR: ("joue", "jouer", "joue-moi", "fais-moi écouter", "écouter", "mets la chanson", "mets la musique"),
        ARY: ("tle9 liya", "tle9", "tla9", "sme3ni", "sme33ni", "sem3ni", "khdem liya musique", "ntsennet", "nsme3"),
    },
    Verb.LIST: {
        EN: ("list", "show all", "what are my", "which"),
        FR: ("liste", "lister", "quels sont mes", "montre-moi", "montre"),
        ARY: ("werrini", "warrini", "wrini", "chno homa"),
    },
    Verb.CREATE: {
        EN: ("create", "make a", "make me a", "write a note", "write down", "note down", "take a note"),
        FR: ("crée", "créer", "écris une note", "prends note", "note"),
        ARY: ("sayeb", "sawb", "kteb", "creyi", "kreyi"),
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
        EN: (
            "what did you do",
            "what did you just do",
            "what have you done",
            "what have you just done",
            "show the journal",
            "show me the journal",
        ),
        FR: ("qu'as-tu fait", "qu'est-ce que tu as fait", "montre le journal", "ouvre le journal"),
        ARY: ("chno derti", "ach derti", "werrini l-journal", "werrini journal"),
    },
    Verb.REMIND: {
        EN: (
            *(
                "remind me",
                "set a reminder",
                "add a reminder",
                "create a reminder",
                "make a reminder",
                "set me a reminder",
            ),
            *("set a timer", "start a timer", "set me a timer", "set an alarm", "set the alarm", "set me an alarm"),
            *("set my alarm", "add an alarm", "wake me up", "wake me"),
        ),
        FR: (
            *(
                "rappelle-moi",
                "rappelle moi",
                "mets un rappel",
                "mets-moi un rappel",
                "ajoute un rappel",
                "crée un rappel",
            ),
            *("programme un rappel", "fais-moi penser", "mets un minuteur", "lance un minuteur", "mets une alarme"),
            *("mets-moi une alarme", "programme une alarme", "mets un réveil", "mets le réveil", "mets mon réveil"),
            *("programme un réveil", "réveille-moi", "réveille moi"),
        ),
        ARY: (
            *("fekkerni", "fekrni", "fakkerni", "fiye9ni", "fey9ni", "fay9ni", "feye9ni", "dir liya rappel"),
            *("dir liya un rappel", "dir liya alarm", "dir liya alarme", "dir liya l'alarme", "dir liya reveil"),
            *("dir liya minuteur", "dir liya timer", "dir alarm", "dir liya reminder"),
        ),
    },
    Verb.UNDO: {
        EN: (
            *("undo that", "undo it", "undo", "put it back", "put them back", "put that back", "revert that"),
            *("bring it back", "bring them back", "restore it", "restore them", "change it back"),
        ),
        FR: (
            *("annule la dernière action", "défais ça", "défais", "reviens en arrière"),
            *("remets-le", "remets-la", "remets-les", "remets ça", "remets comme avant", "remets tout comme avant"),
        ),
        ARY: (
            *("reje3 dakchi", "rejje3 dakchi", "reje3ha", "rejje3ha", "rejje3o", "reje3o", "rejje3hom", "reje3hom"),
            *(
                "rejje3 kolchi kif kan",
                "rejje3ha kif kanet",
                "rejje3o l blasto",
                "rejje3o lblasto",
                "rejje3ha l blastha",
            ),
        ),
    },
    Verb.REPEAT: {
        EN: ("do it again", "do that again", "again", "same again"),
        FR: ("refais-le", "refais ça", "encore une fois", "recommence"),
        ARY: ("3awedha", "3awed dakchi", "3awed nefs l7aja"),
    },
    Verb.CANCEL: {
        EN: ("cancel", "never mind", "nevermind", "stop that", "forget it", "abort"),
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
        EN: (
            "brief me",
            "give me a briefing",
            "give me my briefing",
            "give me the briefing",
            "my briefing",
            "daily briefing",
            "what's up today",
            "start my day",
        ),
        FR: (
            "fais-moi un point",
            "fais le point",
            "briefing du jour",
            "donne-moi mon briefing",
            "donne-moi le briefing",
            "mon briefing",
            "quoi de neuf",
            "commence ma journée",
        ),
        ARY: (
            *("3tini briefing", "3tini l-briefing", "chno jdid", "chno kayn lyoum", "bda nhari", "3tini jdid"),
            *("3tini ljdid", "chno kayn jdid", "3tini chno kayn", "3tini lkholasa dyal nhar"),
        ),
    },
    Verb.REST: {
        EN: ("go to sleep", "go back to sleep"),
        FR: ("va dormir", "rendors-toi", "va te coucher"),
        ARY: ("sir tn3ess", "sir n3ess", "n3ess"),
    },
    Verb.HELP: {
        EN: ("help", "what can you do", "what can i say", "what do you do"),
        FR: ("aide", "que peux-tu faire", "qu'est-ce que tu sais faire"),
        ARY: ("chno t9der dir", "chno ta9der dir", "3awenni", "3aweni"),
    },
}

# Readings of the machine. `memory` alone is the RAM; what NEXUS remembers has its own verbs.
MACHINE: dict[str, tuple[str, ...]] = {
    "cpu": ("cpu", "processor", "processeur", "proc"),
    "memory": ("ram", "rem", "memory", "mémoire", "mémoire vive", "memoire"),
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
    "downloads": ("downloads", "download folder", "téléchargements", "telechargements", "ltelechargements"),
    "documents": ("documents", "my documents", "mes documents", "ldocuments"),
    "desktop": ("desktop", "bureau", "lbureau", "l-bureau", "lbiro"),
    "pictures": ("pictures", "photos", "images"),
    "music": ("music folder", "my music", "dossier musique", "ma musique"),
    "videos": ("videos", "my videos", "mes vidéos", "video folder"),
    "home": ("home folder", "home directory", "dossier personnel", "user folder", "dossier utilisateur"),
}
FOLDER_LABELS = {
    "downloads": "Downloads",
    "documents": "Documents",
    "desktop": "Desktop",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
    "home": "your home folder",
}

# What is played, whatever it is called.
MUSIC_WORDS = frozenset(
    [
        "music",
        "song",
        "songs",
        "track",
        "tracks",
        "playlist",
        "album",
        "musique",
        "chanson",
        "chansons",
        "morceau",
        "titre",
        "ghniya",
        "oghniya",
        "aghani",
        *("lmusique", "l-musique", "lmusic", "zik", "zi9", "moussi9a", "musi9a", "lmusi9a", "mosi9a", "lmosi9a"),
        *("l-mosi9a", "mousi9a", "lmousi9a", "mousiqa", "lghniya", "laghniya"),
    ]
)
# With one of these, whoever wants to hear music leaves it to NEXUS which.
SOME = frozenset(
    [
        *("some", "something", "any", "anything", "bit", "few", "whatever", "random", "nice", "good", "cool"),
        *(
            "chi",
            "7aja",
            "haja",
            "zwin",
            "zwina",
            "peu",
            "quelque",
            "chose",
            "n'importe",
            "quelle",
            "quel",
            "quoi",
            "bonne",
        ),
    ]
)

# "Play it so I can listen": the words after the order say why, not what.
TO_LISTEN = frozenset(
    [
        "nsme3",
        "nsme3ha",
        "nsme3o",
        "nsme3ouha",
        "ntsennet",
        "ntsenet",
        "ntsnt",
        "ntsenetha",
        "listen",
        "hear",
        "ecouter",
        "ecoute",
        "nsme3ou",
    ]
)

# Words that say what kind of thing a name belongs to.
PROJECT_WORDS = frozenset(
    [
        "project",
        "projects",
        "projet",
        "projets",
        "lprojet",
        "l-projet",
        "repo",
        "repos",
        "repository",
        "depot",
        "codebase",
        "mochrou3",
    ]
)
PROGRAM_WORDS = frozenset(
    [
        "app",
        "apps",
        "application",
        "applications",
        "program",
        "programme",
        "logiciel",
        "software",
        "appli",
        "lapp",
        "barnamaj",
    ]
)
SITE_WORDS = frozenset(
    ["site", "website", "web", "page", "webpage", "url", "lsite", "websites", "link", "lien", "online"]
)
FOLDER_WORDS = frozenset(
    [
        "folder",
        "directory",
        "dossier",
        "repertoire",
        "dosi",
        "dossi",
        "folders",
        "dossiers",
        "ldossier",
        "ldosi",
        "ldossi",
    ]
)
FILE_WORDS = frozenset(["file", "files", "fichier", "fichiers", "document", "pdf"])
# “A folder called Work”.
CALLED = frozenset(
    ["called", "named", "appele", "appelee", "nomme", "nommee", "smito", "smitou", "smiyto", "smiytou", "smiytha"]
)
# “No, put it back”: the first word is about what went before.
YES_OR_NO = frozenset(["no", "nope", "nah", "non", "lla", "yes", "yeah", "yep", "oui", "ouais", "iyeh", "ah"])

# Words that carry no meaning for the action, in front of or after a name.
FILLER = frozenset(
    keys(
        "the a an my our your this please now also then for of in on with to from into is are me some up "
        "le la les l un une des du de d mon ma mes ton ta tes ce cette ces s'il te plaît stp pour sur dans "
        "avec aussi maintenant moi au aux en est si sont please thanks merci chokran "
        "dyal dyali dyalo dyalek dial diali l f fi b 3la m3a liya lia 3afak daba ta hta had dak wach khddam "
        "kheddama khdama khddama "
        # “Khdem mezyan”: work well. Without it, a word that sounds like Amazon.
        "mezyan mzyan mezian mzian"
    )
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
    EN: frozenset(
        keys(
            "the my is are and what of for with it please check open start every when you your that want told can could me this"
        )
    ),
    FR: frozenset(
        keys(
            "le la les mon ma mes est et quoi de du des pour avec tous chaque quand dans sur je tu il un une que veux peux moi"
            " ce cette ces qui ne pas merci beaucoup"
            # How a reminder begins: « appeler Youssef », « acheter du pain ».
            " appeler acheter payer sortir prendre aller faire partir envoyer reviser manger boire dormir finir rendre"
            " verifier repondre telephoner travailler etudier nettoyer ranger preparer nourrir arroser recuperer deposer"
            " calcule combien fois moins font divise moyenne"
        )
    ),
    ARY: frozenset(
        keys(
            "w dyal dyali dyalek dial liya lia wach wash wax chno chnou ch7al 3la f had hadak hadik dak daba kol nhar fin"
            " 3afak belli bli ila mn men bghit bghitek bghitk brit britk khoya khouya sahbi sa7bi khassni khasni ghir tani"
            " mazal bach bax l li lik ana nta nti hna temma tmma machi walo bezzaf chwiya dir dirli glt golt goul dghya"
            " kayn kayna rah rani zaama yallah wakha safi 3ndi 3andi 3ndek chokran choukran"
            " fih fiha fihom bih biha lih liha lihom dyalo dyalha dyalhom zid zidli zidha jib jibli khoud kteb ktebli sift"
        )
    ),
}
# Names that hold a digit without being Darija.
SPELLED_WITH_DIGITS = frozenset(
    [
        "w3schools",
        "w3school",
        "mp3",
        "mp4",
        "h264",
        "h265",
        "x64",
        "x86",
        "s3",
        "ec2",
        "neo4j",
        "k8s",
        "i18n",
        "l10n",
        "7zip",
        "7-zip",
        "360",
        "le360",
        "python3",
        "qwen3",
        "qwen3.5",
        "b2b",
        "2fa",
        "oauth2",
        "web3",
        "utf8",
        "utf-8",
        "es6",
        "vue3",
        "f5",
        "f11",
        "f2",
        "md5",
        "sha256",
        "base64",
        "win11",
        "win10",
    ]
)


def phrases(table: dict[Language, tuple[str, ...]]) -> Iterable[tuple[tuple[str, ...], Language]]:
    for language, entries in table.items():
        for entry in entries:
            yield keys(entry), language


# Every word of the lists above, for the module that brings a word to the spelling of the lists.
VOCABULARY = (
    frozenset(
        key
        for phrase in (
            *(phrase for table in VERBS.values() for spoken in table.values() for phrase in spoken),
            *(name for names in MACHINE.values() for name in names),
            *(cue for cues in REPORT_CUES.values() for cue in cues),
            *(name for names in ROLES.values() for name in names),
            *(name for names in FOLDERS.values() for name in names),
            *(cue for cues in QUESTION_CUES.values() for cue in cues),
            *ENVIRONMENT,
            *THIS_PROJECT,
            *EVERYTHING,
        )
        for key in keys(phrase)
    )
    | frozenset(key for phrase in JOINER_PHRASES for key in phrase)
    | frozenset().union(*HINTS.values())
    | (MUSIC_WORDS | TO_LISTEN | PROJECT_WORDS | PROGRAM_WORDS | SITE_WORDS | FOLDER_WORDS | FILE_WORDS)
    | (FILLER | JOINERS)
)
# The ones that are Darija for certain: where two spellings are one word, this is the one a Darija sentence means.
DARIJA = (
    frozenset(key for table in VERBS.values() for phrase in table[ARY] for key in keys(phrase))
    | frozenset(key for cues in (REPORT_CUES[ARY], QUESTION_CUES[ARY]) for cue in cues for key in keys(cue))
    | HINTS[ARY]
)
# The names of things. A sentence in Arabic letters writes them by their sound: `الباكاند`, `السيرفور`.
NOUNS = (
    frozenset(
        key
        for phrase in (
            *(name for names in MACHINE.values() for name in names),
            *(name for names in ROLES.values() for name in names),
            *(name for names in FOLDERS.values() for name in names),
            *ENVIRONMENT,
        )
        for key in keys(phrase)
    )
    | (MUSIC_WORDS | PROJECT_WORDS | PROGRAM_WORDS | SITE_WORDS | FOLDER_WORDS | FILE_WORDS)
) - FILLER
