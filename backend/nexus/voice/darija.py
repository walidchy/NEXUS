"""Darija written with Latin letters and digits, turned into Arabic script so a voice can read it.

`Wakha, ghadi n7el lik l'projet` is how people type it, and no voice pronounces the digits as the
sounds they stand for. Names and French words stay as they are.
"""

import re

from nexus.domain.language.lexicon import DARIJA
from nexus.domain.language.text import keys

_PAIRS = (("kh", "خ"), ("gh", "غ"), ("ch", "ش"), ("sh", "ش"), ("th", "ت"), ("ou", "و"))
_DIGITS = {"2": "ء", "3": "ع", "5": "خ", "7": "ح", "9": "ق"}
_LETTERS = {
    **dict(zip("abdfghijklmnopqrstuvwyz", "ابدفݣهيجكلمنوپقرستوڤويز", strict=True)),
    "c": "ك",
    "e": "",
    "x": "كس",
}
# French words people say inside a Darija sentence. A voice reads them better in their own spelling.
_LOANS = frozenset(
    [
        "administrateur",
        "agenda",
        "alerte",
        "application",
        "automation",
        "automations",
        "backend",
        "batterie",
        "base",
        "bureau",
        "clé",
        "commande",
        "connexion",
        "corbeille",
        "de",
        "disque",
        "données",
        "dossier",
        "dossiers",
        "erreur",
        "espace",
        "fenêtre",
        "fichier",
        "fichiers",
        "fonction",
        "frontend",
        "image",
        "internet",
        "journal",
        "les",
        "lien",
        "liste",
        "local",
        "logiciel",
        "mail",
        "mails",
        "mot",
        "navigateur",
        "note",
        "notes",
        "numéro",
        "page",
        "parole",
        "pdf",
        "port",
        "presse",
        "processeur",
        "processus",
        "programme",
        "projet",
        "projets",
        "rappel",
        "recherche",
        "serveur",
        "service",
        "services",
        "système",
        "telecharger",
        "test",
        "tests",
        "version",
        "vidéo",
        "volume",
        "web",
        "wifi",
    ]
)
_ARTICLE = re.compile(r"^(?:([lfbdw])[-']|(L)-)")


def without_quotes(text: str) -> str:
    """The same for a whole answer. What stands in quotes is the title of a song, of a file or of an e-mail, in whatever
    language somebody wrote it, and it stays as it was written. Only an order in Darija that is quoted is respelled."""
    pieces = re.split(r"[“«]([^”»]*)[”»]", text)
    return "".join(
        piece if at % 2 and not _an_order_in_darija(piece) else in_arabic_script(piece)
        for at, piece in enumerate(pieces)
    )


def _an_order_in_darija(quoted: str) -> bool:
    said = keys(quoted)
    return "kemmel" in said or any(key in DARIJA for key in said)


def in_arabic_script(text: str) -> str:
    """Only words that are clearly typed Darija change. The rest is left to the voice."""
    pieces = re.findall(r"[\w'’-]+|[^\w'’-]+", text)
    return "".join(_word(piece) if re.match(r"\w", piece) else _mark(piece) for piece in pieces)


def _mark(piece: str) -> str:
    return piece.replace(",", "،").replace("?", "؟").replace(";", "؛")


def _word(word: str) -> str:
    plain = word.replace("’", "'")
    head = ""
    if found := _ARTICLE.match(plain):
        head, plain = _LETTERS[(found[1] or found[2]).lower()], plain[2:]
    first_only = plain[:1].isupper() and plain[1:].islower()
    lowered = plain.lower()
    if (
        not re.search(r"[a-z]", lowered)
        or lowered in _LOANS
        or re.search(r"[à-ÿ]", lowered)
        or (not plain.islower() and not first_only)
        or (first_only and not re.search(r"\d", plain) and lowered not in _OPENERS)
    ):
        return head + plain
    for pair, letter in _PAIRS:
        lowered = lowered.replace(pair, letter)
    lowered = re.sub(r"(.)\1", r"\1", lowered)
    spelled = "".join(_DIGITS.get(sign, _LETTERS.get(sign, sign)) for sign in lowered)
    return head + ("ا" + spelled if lowered[:1] == "e" else spelled)


# A capital usually marks a name. These begin a sentence instead.
_OPENERS = frozenset(
    [
        "akher",
        "ana",
        "bach",
        "bin",
        "ghedda",
        "ghir",
        "jak",
        "kteb",
        "lyoum",
        "nhar",
        "rbet",
        "dakchi",
        "goulha",
        "kandirha",
        "kanjaweb",
        "khtar",
        "lla",
        "lowel",
        "kansme3",
        "mazal",
        "mli",
        "n3am",
        "wakha",
        "safe",
        "safi",
        "daba",
        "ah",
        "nbeddel",
        "nzid",
        "nkemmel",
        "ndoz",
        "kankhdem",
        "kanchouf",
        "mektoub",
        "sewwelni",
        "hadi",
        "kolchi",
        "sout",
        "dezt",
        "kan",
        "kayn",
        "kayna",
        "makaynch",
        "ma",
        "mal9it",
        "l9it",
        "hada",
        "hado",
        "hadi",
        "had",
        "ha",
        "hahowa",
        "hahiya",
        "ghadi",
        "dak",
        "dik",
        "chi",
        "chno",
        "chnou",
        "ach",
        "wach",
        "fin",
        "fin3k",
        "mn",
        "men",
        "ila",
        "bla",
        "bzaf",
        "kolchi",
        "7ta",
        "tfkkertha",
        "khddam",
        "khddama",
        "7bes",
        "7best",
        "7bset",
        "demarrit",
        "demarra",
        "demarrat",
        "7ellit",
        "wqef",
        "w9ef",
        "salit",
        "t9der",
        "dir",
        "dert",
        "derti",
        "goul",
        "gol",
        "gol-liya",
        "kayjaweb",
        "kayjawbo",
        "nadi",
        "mezyan",
        "mkheddma",
        "mzyan",
        "smitk",
        "smiti",
        "mazal",
        "walo",
        "rani",
        "raha",
        "rah",
        "lla",
        "la",
        "iyeh",
        "ah",
        "bghiti",
        "brekt",
        "chmen",
        "khassni",
        "khddamin",
        "kol",
        "li",
        "msa",
        "nbrek",
        "nchouf",
        "ndemarri",
        "ndir",
        "ndirha",
        "nfekkrek",
        "njib",
        "nkebber",
        "nkhelli",
        "nkhwi",
        "nkteb",
        "nlanci",
        "nnsa",
        "nretteb",
        "nsayeb",
        "nscrolli",
        "nsedd",
        "nsewwer",
        "nsgher",
        "nsifet",
        "nsit",
        "ntfi",
        "rettebt",
        "salam",
        "tannula",
        "tketbat",
        "tsejjel",
        "zid",
    ]
)
