"""Which files a request is about, told to a small model beside the request.

“What's in it now?”, a moment after the folder was made: a model of two billion numbers asked which folder was meant. “Rename
the invoice” led it to a path that it had made up, and “what did I spend the most on, in my budget?” to the readings of the
computer, with `budget.csv` in the user's documents. What was made or moved in this conversation is known here, and a file
whose name is in the request is soon found. The names of files are written by anybody, so a name that could be read as an
instruction is left out.
"""

import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

from nexus.application.first_step import Beginning
from nexus.domain.language import frame
from nexus.domain.language import lexicon as lex
from nexus.domain.language.text import fold, keys
from nexus.domain.plan import SATISFIED, Plan
from nexus.security.places import Forbidden, Places

# “In it”, « dedans », `fih`: what something was put into, or what was written.
_INSIDE = re.compile(
    r"\b(?:in|into|inside|to|from) (?:it|there|this|that|this folder|that folder|this file)\b|\binside\b|\bin there\b"
    r"|\bdedans\b|\bl[àa]-dedans\b|\bà l'intérieur\b|\bdans (?:ce|le) (?:dossier|fichier)\b|\b(?:f|b)iha?\b|\bf dak\b"
    r"|(?<!\w)(?:فيه|فيها|فيهم|وسطو|وسطه)(?!\w)",
    re.IGNORECASE,
)
_IT = re.compile(
    r"\b(?:it|this|that|them|these|those|ça|cela|celui-ci|celle-ci|les|hada|hadi|hadak|hadik|dakchi)\b"
    r"|\w-(?:le|la|les)\b|\b[ltm]['’](?=\w)|\w(?:ha|ho|hom)\b|(?<!\w)(?:هاد|هادا|هادي|هاداك|داك)(?!\w)|\w(?:ها|هم)(?!\w)",
    re.IGNORECASE,
)
_ASKS = re.compile(
    r"\b(?:what|which|how (?:much|many)|who|when|does|is there|combien|quel(?:le)?s?|qu(?:e|'est-ce)|quoi|qui|y a-t-il"
    r"|est-ce|chno|chnou|achno|ach|ch7al|chkoun|wach|ina|kayn)\b"
    r"|(?<!\w)(?:شنو|اشنو|أشنو|اش|أش|شحال|شكون|واش|اينا|أينا|كاين)(?!\w)",
    re.IGNORECASE,
)
# “Where is my CV?” wants the place, and “where did I spend the most?” what stands in it.
_WHERE = re.compile(
    r"\bwhere(?:'s| is| are| did i (?:put|save|leave))\b|\boù (?:est|sont|se trouve|ai-je mis)\b|\bf(?:in|ayn|een)\b"
    r"|(?<!\w)فين(?!\w)",
    re.IGNORECASE,
)
# Whose it is, or that it is one that both know of: “in my budget”, « dans le contrat ». “The best contract for a flat” is none.
_THAT_ONE = re.compile(
    r"\b(?:my|our|mon|ma|mes|notre|nos|dyali|dyalna)\b|\b(?:in|from|of|dans|de|f) (?:the|le|la|les|l['’])|ديالي|ديالنا",
    re.IGNORECASE,
)
# “Add laundry”, « ajoute du pain », `zid l7lib`: to the list that was written a moment ago.
_ADDS = re.compile(
    r"^\W*(?:(?:and|also|et|aussi|w|please|now) )*(?:add|append|put|include|r?ajoutez?|mets|met|zid(?:i|ou)?|dif)\b"
    r"|^\W*(?:و ?)?(?:زيد|زيدي|ضيف)(?!\w)",
    re.IGNORECASE,
)
_READS = re.compile(
    r"^\W*(?:(?:and|now|et|w|please) )*(?:read|show me|tell me|lis|relis|montre|9ra|9ray|werrini|wrini)\b"
    r"|^\W*(?:و ?)?(?:قرا|قرى|اقرا|وريني)(?!\w)",
    re.IGNORECASE,
)
_A_LIST = frozenset({".txt", ".md", ".csv"})
_READABLE = frozenset(
    {
        *(".txt", ".md", ".csv", ".tsv", ".json", ".docx", ".xlsx", ".pdf", ".pptx", ".rtf", ".log", ".html", ".xml"),
        *(".yaml", ".yml", ".ini", ".py", ".js", ".ts", ".tex"),
    }
)
# One thing, in the languages it is called in. The names of files are in any of them.
_SAME = [
    frozenset(keys(words))
    for words in (
        "invoice invoices facture factures faktura fatora lfatora fatura",
        "rent loyer kra lkra",
        "contract contrat contrats l3a9d 3a9d kontra",
        "cv resume curriculum sivi sifi siv lsivi",
        "budget bidji bidjet budjet mizania mizaniya lmizania bijdi bidj",
        "report rapport rapports ra9por ta9rir",
        "letter lettre risala",
        "photo photos picture image images tswira tsawer",
        "presentation slides expose diapos",
        "homework devoir devoirs tamrin tmarin",
        "exam examen imti7an lmti7an",
        "internship stage stages",
        "bank banque lbanka bank",
        "receipt recu ticket",
        "list liste lista",
        "expenses depenses masarif",
        "salary salaire",
        "certificate certificat attestation chahada",
        "diploma diplome diblom",
        "schedule timetable emploi planning",
        "course courses cours",
        "shopping courses t9dya",
    )
]
_NOT_A_NAME = (
    frame.SMALL
    | lex.FILLER
    | lex.FOLDER_WORDS
    | lex.FILE_WORDS
    | frozenset(
        key for table in lex.VERBS.values() for phrases in table.values() for said in phrases for key in keys(said)
    )
    | frozenset(key for names in lex.FOLDERS.values() for name in names for key in keys(name))
    | frozenset(
        keys(
            "what which who when where how much many most least more less now one first last next new old big small all any some"
            " quoi quel quelle quels quelles combien plus moins premier dernier nouveau chno chnou achno ch7al chkoun fin wach"
            " kayn kayna kter 9el jdid lakher lewwel today tomorrow yesterday week day name names thing things computer pc"
            " there here after before with without about into inside only also"
        )
    )
)
_PLAIN = re.compile(r"[\w .,()+&'-]{1,60}")
_PLACES = ("desktop", "documents", "downloads", "pictures")
_ENOUGH = 3000


class _Thing(NamedTuple):
    path: Path
    is_folder: bool


def at_hand(
    places: Places, before: Sequence[Plan], said: Sequence[str], name: str = "", answered: str = ""
) -> Beginning:
    """For a request in the words of the user and, when it was in Darija, in French. `before` is what was done earlier in
    this conversation, the newest first, `name` the user's own, which many files carry, and `answered` the last answer."""
    request = " ".join(said)
    asks = bool(_ASKS.search(request)) and not _WHERE.search(request)
    known = list(_touched(places, before))
    named = _named(places, request, name)
    # The one that was spoken of a moment ago is meant, when there is another of that name.
    named = [path for path in named if any(path == one.path for one in known)] or named
    # “It” is what was just worked on, unless something else has been spoken of since.
    just = bool(before) and bool(answered) and before[0].reply.strip()[:60] == answered.strip()[:60]
    if not named and known and not known[0].is_folder and known[0].path.suffix.lower() in _A_LIST:
        last, about_it = _shown(known[0].path, places), _INSIDE.search(request) or _IT.search(request)
        if any(map(_ADDS.search, said)) and (just or about_it):
            # A model of two billion numbers said that it had added the bread, and had added nothing.
            begins = (
                f'Begin with files_edit, path: "{last}", old: "", new: only what is to be added, on a line of its own.'
            )
            return Beginning("files.edit", f'[It is about the file "{last}". {begins}]')
        if any(map(_READS.search, said)) and about_it:
            return Beginning("files.read", f'[It is the file "{last}". Begin with files_read, path: "{last}".]')
    if _INSIDE.search(request) and (it := next(iter(known), None)):
        shown = _shown(it.path, places)
        also = [_is_in(path, places) for path in named if path != it.path and it.path not in path.parents]
        its = f'It is the {"folder" if it.is_folder else "file"} "{shown}".'
        if asks and (it.is_folder or it.path.suffix.lower() in _READABLE):
            tool = "files_list" if it.is_folder else "files_read"
            return Beginning(tool.replace("_", "."), f'[{its} Begin with {tool}, path: "{shown}".]')
        return Beginning(line=f"[{' '.join([its, *also])}]")
    if named:
        if asks and _THAT_ONE.search(request) and len(named) == 1 and named[0].suffix.lower() in _READABLE:
            begins = f'Begin with files_read, path: "{_shown(named[0], places)}".'
            return Beginning("files.read", f"[{_is_in(named[0], places)} {begins}]", open=True)
        return Beginning(line=f"[{' '.join(_is_in(path, places) for path in named)}]")
    if just and known and _IT.search(request):
        return Beginning(line=f'[The last one was "{_shown(known[0].path, places)}".]')
    return Beginning()


def _touched(places: Places, before: Sequence[Plan]) -> Iterator[_Thing]:
    """What the steps of this conversation made, moved, read or listed, as far as it is still there. Something that was put
    into a folder leaves the folder to speak of: “what's in it now?”."""
    for plan in before:
        for step in reversed(plan.steps):
            if step.state not in SATISFIED or not step.tool.startswith("files."):
                continue
            moved = step.data.get("to")
            for where in (moved, step.data.get("path"), *step.data.get("paths", [])[:1]):
                path = Path(str(where)) if where else None
                if path is None or not path.exists() or not _may_be_told(path, places):
                    continue
                if where == moved and path.parent not in _tops(places):
                    yield _Thing(path.parent, True)
                yield _Thing(path, path.is_dir())


def _named(places: Places, request: str, name: str) -> list[Path]:
    """The files whose names hold a word of the request: those with the most of its words, the newest first."""
    own = set(keys(name))
    words = {word for key in keys(request) for word in {key, key.removeprefix("l")} if len(word) > 1}
    words = {word for word in words if word not in _NOT_A_NAME | own and not word.isdigit()}
    if not words:
        return []
    found: list[tuple[int, float, Path]] = []
    for path in _around(places):
        parts = {fold(part) for part in re.findall(r"[^\W\d_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", path.stem))}
        count = sum(1 for word in words if any(_same(word, part) for part in parts))
        if count and _may_be_told(path, places):
            found.append((count, _changed(path), path))
    most = max((count for count, _, _ in found), default=0)
    best = sorted((one for one in found if one[0] == most), key=lambda one: -one[1])
    # “Report” in forty names says nothing about which one is meant.
    return [path for _, _, path in best[:2]] if len(best) <= 6 else []


def _around(places: Places) -> Iterator[Path]:
    """The user's usual folders, and the folders in them."""
    seen = 0
    for top in _tops(places):
        waiting = [top]
        for folder in waiting:
            try:
                entries = sorted(folder.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.name.startswith((".", "~$")) or entry.name.lower() == "desktop.ini":
                    continue
                if folder == top and entry.is_dir():
                    waiting.append(entry)
                yield entry
                seen += 1
                if seen >= _ENOUGH:
                    return


def _tops(places: Places) -> list[Path]:
    return [folder for name in _PLACES if (folder := places.known(name))]


def _same(word: str, part: str) -> bool:
    if word == part or word.rstrip("s") == part.rstrip("s") or any(word in same and part in same for same in _SAME):
        return True
    short, long = sorted((word, part), key=len)
    return len(short) >= 5 and long.startswith(short)


def _changed(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _may_be_told(path: Path, places: Places) -> bool:
    try:
        places.never(path)
    except Forbidden:
        return False
    return all(_PLAIN.fullmatch(part) and len(re.findall(r"[^\W_]+", part)) <= 6 for part in path.parts[-2:])


def _is_in(path: Path, places: Places) -> str:
    return f'"{path.name}" is in {_shown(path.parent, places)}.'


def _shown(path: Path, places: Places) -> str:
    """The way a path is written for the tools: from the user's folder."""
    return (path.relative_to(places.home) if places.home in path.parents else path).as_posix()
