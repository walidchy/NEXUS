"""Files in the user's own folders. Every change can be undone, and nothing is ever replaced unseen.

Outside those folders a change is shown first, whatever the access level. The folders of the system,
and every place that can hold keys, stay closed.
"""

import asyncio
import base64
import contextlib
import fnmatch
import hashlib
import heapq
import os
import re
import shutil
import time
import zipfile
from collections import Counter
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ConfigDict
from rapidfuzz import fuzz
from send2trash import send2trash

from nexus.application.knowledge import Look
from nexus.application.say import say
from nexus.domain.clock import now
from nexus.domain.language.text import brief, fold
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure import documents, office
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.security.redaction import HIDDEN, redact
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

# What one request may bring back to a model: a laptop's model reads a few thousand words at a time.
READ_CHARS = 6000
_LISTED = 120

KINDS: dict[str, frozenset[str]] = {
    "Images": frozenset(["jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "heic", "tif", "tiff", "ico", "raw"]),
    "Documents": frozenset(
        ["pdf", "doc", "docx", "odt", "rtf", "txt", "md", "epub", "ppt", "pptx", "odp", "xls", "xlsx", "ods", "csv"]
    ),
    "Videos": frozenset(["mp4", "mkv", "mov", "avi", "webm", "wmv", "m4v"]),
    "Music": frozenset(["mp3", "wav", "flac", "ogg", "m4a", "aac", "opus"]),
    "Archives": frozenset(["zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "iso"]),
    "Installers": frozenset(["exe", "msi", "msix", "dmg", "pkg", "deb", "rpm", "appimage", "apk"]),
    "Code": frozenset(
        [
            "py",
            "js",
            "ts",
            "tsx",
            "jsx",
            "html",
            "css",
            "json",
            "yml",
            "yaml",
            "toml",
            "java",
            "kt",
            "php",
            "rb",
            "go",
            "rs",
            "c",
            "cpp",
            "h",
            "sql",
            "ipynb",
            "sh",
            "ps1",
            "bat",
        ]
    ),
}
# How people and models call them.
_KIND_OF = {
    **dict.fromkeys(("image", "images", "photo", "photos", "picture", "pictures", "pics"), "Images"),
    **dict.fromkeys(("video", "videos", "movie", "movies", "films"), "Videos"),
    **dict.fromkeys(("music", "musique", "audio", "song", "songs", "sounds"), "Music"),
    **dict.fromkeys(("document", "documents", "docs"), "Documents"),
    **dict.fromkeys(("archive", "archives", "zips"), "Archives"),
    **dict.fromkeys(("installer", "installers"), "Installers"),
}
# What the name of a file ends with. Somebody may want a folder called "v1.2", and nobody one called "todo.txt".
_ENDINGS = frozenset().union(*KINDS.values())
# A file that is still being written keeps one of these until it is complete.
_UNFINISHED = frozenset({"crdownload", "part", "partial", "tmp", "download"})
# What nobody can write as a text, by its ending.
_NO_TEXT = frozenset(
    {
        *("pdf", "doc", "xls", "ppt", "pptx", "odt", "ods", "odp", "rtf", "png", "jpg", "jpeg", "gif", "webp", "bmp"),
        *("mp3", "mp4", "wav", "ogg", "mov", "avi", "mkv", "zip", "rar", "7z", "gz", "exe", "dll", "msi", "lnk"),
    }
)
# What is only read. A page or a script can do something when it is opened.
_TO_READ = frozenset({"txt", "md", "csv", "docx", "xlsx"})
# Files that have a name and no ending.
_WITHOUT_ENDING = frozenset({"readme", "license", "makefile", "dockerfile", "changelog", "procfile"})


def _scope(box: Toolbox, *said: str, change: bool = True) -> Scope:
    try:
        paths = [box.places.locate(path, change=change) for path in said]
    except Forbidden as error:
        return Scope(key="files:" + "|".join(said), label=", ".join(said), forbidden=str(error))
    folders = sorted({str(path if path.is_dir() else path.parent) for path in paths})
    return Scope(
        key="files:" + "|".join(folders),
        label=", ".join(str(path) for path in paths),
        outside=change and not all(box.places.own(path) for path in paths),
        within=_within(box, *paths) if change else "",
    )


def _within(box: Toolbox, *paths: Path) -> str:
    """The one project or folder a change stays in. Nothing for the user's whole folder, and for two places."""
    grounds = {box.places.ground(path) for path in paths}
    return str(*grounds) if len(grounds) == 1 and box.places.home not in grounds else ""


def the_file(box: Toolbox, said: str) -> Path:
    """The file that is meant, also when only its name was said and there is exactly one such file."""
    path = box.places.locate(said)
    if not path.exists() and len(near := [found for found in box.places.named(said) if found.is_file()]) == 1:
        path = near[0]
    if not path.is_file():
        raise ToolError(f"{path} is a folder. Use files.list.") if path.is_dir() else _missing(box, said, path)
    return path


def looked_at(box: Toolbox, said: str) -> Scope:
    """What is touched when a file is only read."""
    return _scope(box, said, change=False)


def _downloaded(box: Toolbox, path: Path) -> bool:
    """Whether a file came from outside: it lies where the browser puts what it fetches."""
    downloads = box.places.folders["downloads"]
    return path == downloads or downloads in path.parents


def _missing(box: Toolbox, said: str, path: Path) -> ToolError:
    """Not there. If the name exists somewhere near, the error says where, so the next try is the right one."""
    near = [str(found) for found in box.places.named(said) if found != path]
    return ToolError(
        f"{path} does not exist." + (f" Did you mean {' or '.join(near[:3])}?" if near else ""), absent=True
    )


def _where_to(box: Toolbox, path: str, destination: str) -> str:
    """Where a file is to go. A new name alone, like `final.txt`, means the folder the file is in.

    Two real models renamed a file of the desktop that way, and it left the desktop. A name that is a folder of the
    user's, like `Pictures`, is that folder.
    """
    name, folder = destination.strip().strip("\"'"), re.match(r".*[\\/]", path.strip().strip("\"'"))
    if folder is None or not name or re.search(r"[\\/~%$]", name) or name in {".", ".."}:
        return destination
    known = box.places.known(name.casefold()) is not None or (box.places.home / name).exists()
    return destination if known else folder.group() + name


def _landing(origin: Path, place: Path) -> Path:
    """The path a file gets. Inside a folder it keeps its name, and nothing that is there is replaced."""
    if place.is_dir():
        return _free(place / origin.name)
    if origin.is_file() and origin.suffix and not place.suffix and place.name.casefold() not in _WITHOUT_ENDING:
        # A folder was meant, and `photo.jpg` would become a file called `Holidays`.
        raise ToolError(
            f"There is no folder {place}. Make it first with files.folder, or write the new name with its ending, "
            f"like {place.name}{origin.suffix}."
        )
    return _free(place)


def _wanted(name: str, only: str) -> bool:
    """Whether a file is one of those: `images`, `*.pdf`, `jpg, png`. Nothing said means every file."""
    name = name.casefold()
    for part in filter(None, map(str.strip, re.split(r"[,;]", only.casefold()))):
        if kind := _KIND_OF.get(part):
            if Path(name).suffix[1:] in KINDS[kind]:
                return True
        elif fnmatch.fnmatch(name, part if re.search(r"[*?.\[]", part.lstrip(".")) else f"*.{part.lstrip('.')}"):
            return True
    return not only.strip()


def _chosen(box: Toolbox, said: str, origin: Path, only: str) -> list[Path]:
    """What is moved or copied: one thing, or the files of a folder that match."""
    if not origin.exists():
        raise _missing(box, said, origin)
    if not only.strip():
        return [origin]
    if not origin.is_dir():
        raise ToolError(f"{origin.name} is a file. `only` is for a folder with many files.")
    found = [path for path in sorted(origin.iterdir()) if path.is_file() and _wanted(path.name, only)]
    allowed = []
    for path in found:
        with contextlib.suppress(Forbidden):
            box.places.never(path)
            allowed.append(path)
    if not allowed:
        raise ToolError(f"There is no such file in {origin} ({only}).", absent=True)
    return allowed


def _pack(box: Toolbox, chosen: list[Path], target: Path) -> int:
    """A zip of these files and folders. What holds keys stays out of it, and so does the zip itself."""
    count, packed_so_far = 0, 0
    try:
        with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as held:
            for top in chosen:
                inside = sorted(top.rglob("*")) if top.is_dir() else [top]
                for path in inside:
                    if path == target or path.is_symlink() or not path.is_file():
                        continue
                    try:
                        box.places.never(path)
                    except Forbidden:
                        continue
                    packed_so_far += path.stat().st_size
                    if packed_so_far > _PACKED:
                        raise ToolError(f"{top.name} is too large to pack ({_size(packed_so_far)} so far).")
                    held.write(path, path.relative_to(top.parent))
                    count += 1
    except BaseException as error:
        target.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise ToolError(f"It could not be packed: {error.strerror or error}.") from error
        raise
    if not count:
        target.unlink(missing_ok=True)
        raise ToolError("There is nothing in it to pack.")
    return count


def _free(path: Path) -> Path:
    """`report.pdf` → `report (2).pdf` when the name is taken. Nothing is ever overwritten."""
    candidate, number = path, 1
    while candidate.exists():
        number += 1
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
    return candidate


class FindParams(Params):
    text: str


class FilesFind(Tool[FindParams]):
    name = "files.find"
    risk = Risk.READ_ONLY
    summary = (
        "Find a file or folder in the user's folders by its name or a part of it, like cv, invoice or *.pdf, or by the "
        "words that are written in it, like rent apartment."
    )
    brings = frozenset({"private"})
    params = FindParams
    offered = True

    def title(self, params: FindParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, text=params.text)

    def scope(self, params: FindParams, box: Toolbox) -> Scope:
        return Scope(key="knowledge", label="Your folders")

    async def run(self, params: FindParams, box: Toolbox) -> Outcome:
        named, files = await asyncio.to_thread(_by_name, box, params.text)
        look, found = Look([]), []
        if not _is_a_name(params.text, named):
            seconds = _LOOKING_ON if named else _LOOKING_INSIDE
            look = await asyncio.to_thread(box.knowledge.look_inside, files, params.text, seconds)
            read = {row["path"] for row in look.passages}
            kept = [row for row in await box.knowledge.search(params.text) if row["path"] not in read]
            found = [*look.passages, *(row for row in kept if Path(row["path"]).is_file())][:_PASSAGES]
        if not found and not named:
            why = f"Nothing matches “{params.text}” in your folders."
            if look.left:
                why += f" I looked inside the newest {look.looked} files. {look.left} more are too many for one look."
            raise ToolError(why)
        facts, told, summary = [], [], []
        if named:
            shown = ", ".join(path.name for path in named[:3])
            facts.append(Fact(key="fact.found_files", values={"count": len(named), "names": shown}))
            told.append("By name:\n" + "\n".join(f"{path}{_beside(path)}" for path in named))
            summary.append(f"{len(named)} by name")
        if found:
            told.append("By content:\n" + "\n".join(f"{row['path']}: {row['excerpt']['text']}" for row in found))
            places = "one place" if len(found) == 1 else f"{len(found)} places"
            where = len({row["path"] for row in found})
            summary.append(f"{places} in {'one file' if where == 1 else f'{where} files'}")
        if found and not named:
            # What has the name is what was meant. What else holds the same words is only told to a model.
            titles = ", ".join(list(dict.fromkeys(row["title"] for row in found))[:3])
            words = brief(found[0]["excerpt"]["text"], _SAID)
            key = "fact.found_one" if len(found) == 1 else "fact.found"
            facts.append(Fact(key=key, values={"count": len(found), "names": titles, "text": words}))
            if look.left:
                facts.append(Fact(key="fact.looked_inside", values={"count": look.looked, "left": look.left}))
        return Outcome(
            summary=", ".join(summary),
            facts=facts,
            data={"passages": found, "paths": [str(path) for path in named]},
            told="\n".join(told),
        )


# Folders that hold thousands of files nobody looks for by name.
_THICKETS = frozenset({"node_modules", "__pycache__", "venv", "env", "site-packages", "target", "dist", "appdata"})
_FOUND, _DEEP, _LOOKING, _TOP = 12, 6, 4.0, 25
# Seconds for reading what is written in the files: when nothing has the name, and when something has.
_LOOKING_INSIDE, _LOOKING_ON, _PASSAGES = 10.0, 1.5, 8
# Letters of the first place that are read out with the answer.
_SAID = 160
# How much one zip may take in.
_PACKED = 4_000_000_000


def _is_a_name(text: str, named: list[Path]) -> bool:
    """`*.pdf`, `check.py`, and `cv` when a file is called just that: what is written in the files does not matter."""
    said = fold(text).strip()
    return "*" in said or documents.kind_of(Path(said)) is not None or any(fold(path.stem) == said for path in named)


def _by_name(box: Toolbox, text: str) -> tuple[list[Path], list[tuple[Path, os.stat_result]]]:
    """Files and folders whose name holds these words, the closest first and the newest before the others, and every
    file that was passed on the way.

    It looks level by level, so what lies near the top is found before the time is up.
    """
    wanted, words = text.strip().strip("\"'").casefold(), fold(text).replace("*", " ").split()
    if not words:
        return [], []
    found: list[tuple[int, float, Path]] = []
    files: list[tuple[Path, os.stat_result]] = []
    for path, inside, facts in _around(box, [*box.places.roots, box.places.home], _DEEP):
        if not inside:
            files.append((path, facts))
        name = path.name.casefold()
        near = 0 if name == wanted else 1 if path.stem.casefold() == wanted else 2
        if near < 2 or fnmatch.fnmatch(name, wanted) or all(word in fold(path.name) for word in words):
            found.append((near, -facts.st_mtime, path))
    return [path for _, _, path in sorted(found)[:_FOUND]], files


def _around(box: Toolbox, folders: list[Path], deep: int) -> Iterator[tuple[Path, bool, os.stat_result]]:
    """What lies in these folders and below them, whether it is a folder, and its size and date.

    It goes level by level, so what lies near the top is seen before the time is up.
    """
    level, until, seen = list(dict.fromkeys(folders)), time.monotonic() + _LOOKING, set[Path]()
    for _ in range(deep):
        below: list[Path] = []
        for folder in level:
            if folder in seen or time.monotonic() > until:
                continue
            seen.add(folder)
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                name, path = entry.name.casefold(), Path(entry.path)
                if name.startswith((".", "~$")) or name in _THICKETS:
                    continue
                try:
                    box.places.never(path)
                    inside, facts = entry.is_dir(follow_symlinks=False), entry.stat(follow_symlinks=False)
                except (Forbidden, OSError):
                    continue
                if inside:
                    below.append(path)
                yield path, inside, facts
        level = below


def _beside(path: Path) -> str:
    try:
        facts = path.stat()
    except OSError:
        return ""
    when = f"{datetime.fromtimestamp(facts.st_mtime):%Y-%m-%d}"
    return f"  (folder, {when})" if path.is_dir() else f"  ({_size(facts.st_size)}, {when})"


class FolderParams(Params):
    name: str
    place: str = "documents"


class FilesFolder(Tool[FolderParams]):
    name = "files.folder"
    risk = Risk.SENSITIVE
    spreads = "files"
    summary = (
        "Make an empty folder, like Work or Photos 2026. `place` is the folder it goes in: a path, or documents, "
        "desktop, downloads. A name like notes.txt or app.py is a file: make it with files.write."
    )
    params = FolderParams
    offered = True

    def _path(self, params: FolderParams, box: Toolbox) -> Path:
        if any(char in params.name for char in '<>:"/\\|?*') or params.name.strip(". ") == "":
            raise Forbidden("This name cannot be used for a folder.")
        return box.places.locate(str(box.places.locate(params.place, change=True) / params.name.strip()), change=True)

    def title(self, params: FolderParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.name)

    def scope(self, params: FolderParams, box: Toolbox) -> Scope:
        try:
            path = self._path(params, box)
        except Forbidden as error:
            return Scope(key=f"files:{params.place}", label=params.name, forbidden=str(error))
        return Scope(
            key=f"files:{path.parent}",
            label=str(path),
            outside=not box.places.own(path),
            within=_within(box, path.parent),
        )

    def adds(self, params: FolderParams, box: Toolbox) -> bool:
        return True

    async def satisfied(self, params: FolderParams, box: Toolbox) -> Outcome | None:
        path = self._path(params, box)
        return Outcome(summary=f"{path} already exists", data={"path": str(path)}) if path.is_dir() else None

    async def run(self, params: FolderParams, box: Toolbox) -> Outcome:
        path = self._path(params, box)
        if path.suffix[1:].casefold() in _ENDINGS:
            # Small models make a folder called todo.txt, and then cannot write the file.
            raise ToolError(f"{path.name} is the name of a file and not of a folder. Make it with files.write.")
        path.mkdir(parents=True)
        return Outcome(summary=f"Created {path}", data={"path": str(path)}, undo={"path": str(path)})

    async def verify(self, params: FolderParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path = Path(outcome.data["path"])
        return [Evidence(ok=path.is_dir(), label=f"{path.name} exists")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        path = box.places.locate(saved["path"], change=True)
        try:
            path.rmdir()  # refuses a folder that has been used since
        except OSError as error:
            raise ToolError(f"{path.name} is no longer empty, so it stays.") from error
        return Outcome(summary=f"Removed the empty folder {path.name}")


class NoteParams(Params):
    text: str


class FilesNote(Tool[NoteParams]):
    name = "files.note"
    risk = Risk.SENSITIVE
    summary = "Add a line to today's note in Documents/NEXUS."
    params = NoteParams

    def _path(self, box: Toolbox) -> Path:
        return box.places.folders["documents"] / "NEXUS" / f"{now().astimezone():%Y-%m-%d}.md"

    def title(self, params: NoteParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: NoteParams, box: Toolbox) -> Scope:
        return _scope(box, str(self._path(box)))

    async def run(self, params: NoteParams, box: Toolbox) -> Outcome:
        path = self._path(box)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = f"- {now().astimezone():%H:%M} {params.text}\n"
        header = "" if path.exists() else f"# {now().astimezone():%Y-%m-%d}\n\n"
        with path.open("a", encoding="utf-8") as file:
            file.write(header + line)
        return Outcome(
            summary=f"Added to {path.name}",
            facts=[Fact(key="fact.remembered")],
            data={"path": str(path)},
            undo={"path": str(path), "line": line},
        )

    async def verify(self, params: NoteParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path = Path(outcome.data["path"])
        written = path.is_file() and params.text in path.read_text(encoding="utf-8")
        return [Evidence(ok=written, label=f"The note is in {path.name}")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        path = box.places.locate(saved["path"], change=True)
        text = path.read_text(encoding="utf-8")
        if saved["line"] not in text:
            raise ToolError("The note was edited since.")
        path.write_text(text.replace(saved["line"], "", 1), encoding="utf-8")
        return Outcome(summary="Removed the note")


class MoveParams(Params):
    path: str
    # The folder it goes to. Empty leaves it where it is, for a new name.
    destination: str = ""
    # A new name, without a folder.
    name: str = ""
    # With a folder as `path`: only these files in it.
    only: str = ""


class FilesMove(Tool[MoveParams]):
    name = "files.move"
    risk = Risk.SENSITIVE
    spreads = "files"
    summary = (
        "Move a file or folder: `destination` is the folder it goes to, like Pictures. Or rename it: `name` is the new "
        "name, like final.txt. For many files at once, `path` is their folder and `only` says which: images, videos, "
        "music, documents, or a pattern like *.pdf. Then `name` holiday-* puts holiday- before each old name, and "
        "`name` trip makes trip-1, trip-2 and so on, in their order. An existing file is never replaced."
    )
    params = MoveParams
    offered = True

    def title(self, params: MoveParams, box: Toolbox, language: Language) -> str:
        name = f"{Path(params.path).name} ({params.only})" if params.only else Path(params.path).name
        return say(self.name, language, name=name, place=params.destination or params.name)

    @staticmethod
    def _to(params: MoveParams, box: Toolbox) -> str:
        """Where it goes, with its new name if it gets one."""
        if params.only.strip():
            return params.destination.strip() or params.path
        if not params.name.strip():
            return _where_to(box, params.path, params.destination)
        if re.search(r"[\\/]", params.name):
            return params.name
        origin, name = box.places.locate(params.path), params.name.strip()
        if origin.is_file() and not Path(name).suffix:
            name += origin.suffix
        return str((box.places.locate(params.destination) if params.destination.strip() else origin.parent) / name)

    def scope(self, params: MoveParams, box: Toolbox) -> Scope:
        try:
            return _scope(box, params.path, self._to(params, box) or params.path)
        except Forbidden as error:
            return Scope(key=f"files:{params.path}", label=params.path, forbidden=str(error))

    async def run(self, params: MoveParams, box: Toolbox) -> Outcome:
        origin, said = box.places.locate(params.path, change=True), self._to(params, box)
        if not said.strip():
            raise ToolError("Say where it goes with `destination`, or its new name with `name`.")
        place = box.places.locate(said, change=True)
        chosen = _chosen(box, params.path, origin, params.only)
        if chosen == [origin] and origin in (*box.places.roots, box.places.home):
            # A real model was asked for the photos, and moved the whole Downloads folder.
            raise ToolError(
                f"{origin.name} is one of the user's own folders and stays where it is. To take the files in it, say "
                "which with `only`, like images or *.pdf. To pack it, use files.copy with `zip`."
            )
        if chosen == [origin] and origin in (place, *place.parents):
            raise ToolError("A folder cannot be moved inside itself.")
        if place == chosen[0].parent and not (params.only and params.name.strip()):
            # A real model meant to rename two photos that way, and said that it had.
            what = "They are" if params.only else f"{origin.name} is"
            how = "`name`, with a star for the old name, like new-*" if params.only else "its new name as `name`"
            raise ToolError(f"{what} in {place} already. To rename, give {how}.")
        if params.only and not place.is_dir():
            place.mkdir(parents=True, exist_ok=True)
        moves = []
        for number, path in enumerate(chosen, start=1):
            if params.only and params.name.strip():
                target = _free(place / _renamed(path, params.name.strip(), number if len(chosen) > 1 else 0))
            else:
                target = _landing(path, place)
            target.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.move, str(path), str(target))
            moves.append([str(path), str(target)])
        return Outcome(
            summary=f"Moved to {moves[0][1]}" if len(moves) == 1 else f"Moved {len(moves)} files to {place}",
            data={"from": moves[0][0], "to": moves[0][1], "count": len(moves)},
            told=_told_many("Moved", moves, place) if params.only else "",
            undo={"moves": moves},
        )

    async def verify(self, params: MoveParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        moves = [(Path(origin), Path(target)) for origin, target in outcome.undo["moves"]] if outcome.undo else []
        moved = all(target.exists() and not origin.exists() for origin, target in moves)
        name = moves[0][1].name if len(moves) == 1 else f"{len(moves)} files"
        return [Evidence(ok=moved, label=f"{name} is in its new place" if len(moves) == 1 else f"{name} are there")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        return await _move_back(saved["moves"], box)


def _renamed(path: Path, wanted: str, number: int) -> str:
    """The new name of one file of many: `holiday-*` keeps the old name after it, and `trip` counts `trip-1.jpg`.
    When there is only one, its new name is what was said."""
    stem = Path(wanted).stem if Path(wanted).suffix.casefold() == path.suffix.casefold() else wanted
    if re.search(r"[\\/]", stem):
        raise ToolError("`name` is a name, without a folder. The folder goes in `destination`.")
    if "*" in stem:
        return stem.replace("*", path.stem) + path.suffix
    # `trip-1.jpg` for three photos is the name of the first of them. `trip 2026` is a name.
    first = re.fullmatch(r"(.*[^\d])(0*1)", stem)
    if number and first:
        return f"{first[1]}{number:0{len(first[2])}}{path.suffix}"
    return (f"{stem}-{number}" if number else stem) + path.suffix


def _told_many(done: str, pairs: list[list[str]], place: Path) -> str:
    names = [Path(target).name for _, target in pairs]
    more = f" and {len(names) - 20} more" if len(names) > 20 else ""
    return f"{done} {len(names)} files to {place}: {', '.join(names[:20])}{more}."


async def _move_back(moves: list[list[str]], box: Toolbox) -> Outcome:
    returned = 0
    for origin, target in reversed(moves):
        source, home = box.places.locate(target, change=True), box.places.locate(origin, change=True)
        if source.exists() and not home.exists():
            home.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(shutil.move, str(source), str(home))
            returned += 1
    for folder in {Path(target).parent for _, target in moves}:
        if folder.is_dir() and not any(folder.iterdir()) and folder.name in KINDS:
            folder.rmdir()
    if returned < len(moves):
        return Outcome(summary=f"Moved {returned} of {len(moves)} files back. The others were changed since.")
    return Outcome(summary=f"Moved {returned} files back" if returned != 1 else "Moved it back")


class TrashParams(Params):
    path: str


class FilesTrash(Tool[TrashParams]):
    name = "files.trash"
    risk = Risk.SENSITIVE
    summary = "Send a file or folder to the recycle bin, where it can be restored."
    params = TrashParams
    offered = True

    def title(self, params: TrashParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: TrashParams, box: Toolbox) -> Scope:
        scope = _scope(box, params.path)
        if scope.forbidden is None and box.places.locate(params.path, change=True) in (
            *box.places.roots,
            box.places.home,
        ):
            return scope.model_copy(update={"forbidden": "NEXUS does not remove a whole personal folder"})
        # One permission covers one file, never the folder around it.
        return scope.model_copy(update={"key": f"trash:{scope.label}"})

    async def run(self, params: TrashParams, box: Toolbox) -> Outcome:
        path = box.places.locate(params.path, change=True)
        if not path.exists():
            raise _missing(box, params.path, path)
        try:
            await asyncio.to_thread(send2trash, str(path))
        except OSError as error:
            raise ToolError(f"The system could not move it to the recycle bin: {error}.") from error
        return Outcome(summary=f"{path.name} is in the recycle bin", data={"path": str(path)})

    async def verify(self, params: TrashParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path = Path(outcome.data["path"])
        return [Evidence(ok=not path.exists(), label=f"{path.name} left its folder")]


class OrganiseParams(Params):
    path: str


class FilesOrganise(Tool[OrganiseParams]):
    name = "files.organise"
    risk = Risk.SENSITIVE
    summary = "Sort the loose files of a folder into subfolders by kind."
    params = OrganiseParams
    limit = 300.0

    def plan(self, params: OrganiseParams, box: Toolbox) -> list[tuple[Path, str]]:
        folder = box.places.locate(params.path, change=True)
        if not folder.is_dir():
            return []
        loose = []
        for file in sorted(folder.iterdir()):
            suffix = file.suffix.lower().lstrip(".")
            if not file.is_file() or file.is_symlink() or file.name.startswith(".") or suffix in _UNFINISHED:
                continue
            if time.time() - file.stat().st_mtime < 30:
                continue  # it may still be downloading
            kind = next((kind for kind, known in KINDS.items() if suffix in known), None)
            if kind:
                loose.append((file, kind))
        return loose

    def title(self, params: OrganiseParams, box: Toolbox, language: Language) -> str:
        try:
            loose, folder = self.plan(params, box), box.places.locate(params.path, change=True)
        except (Forbidden, OSError):
            return say(self.name, language, count=0, name=params.path)
        return say(self.name, language, count=len(loose), name=folder.name)

    def scope(self, params: OrganiseParams, box: Toolbox) -> Scope:
        scope = _scope(box, params.path)
        if scope.forbidden:
            return scope
        kinds = Counter(kind for _, kind in self.plan(params, box))
        detail = ", ".join(f"{count} to {kind}" for kind, count in kinds.most_common())
        return scope.model_copy(update={"label": f"{scope.label} ({detail or 'nothing to sort'})"})

    async def run(self, params: OrganiseParams, box: Toolbox) -> Outcome:
        folder, moves = box.places.locate(params.path, change=True), []
        for file, kind in self.plan(params, box):
            target = _free(folder / kind / file.name)
            target.parent.mkdir(exist_ok=True)
            await asyncio.to_thread(shutil.move, str(file), str(target))
            moves.append([str(file), str(target)])
        fact = Fact(key="fact.organised", values={"count": len(moves), "name": folder.name})
        return Outcome(
            summary=f"Sorted {len(moves)} files",
            facts=[fact],
            data={"moves": len(moves)},
            undo={"moves": moves} if moves else None,
        )

    async def verify(self, params: OrganiseParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        moves = (outcome.undo or {}).get("moves", [])
        missing = [target for _, target in moves if not Path(target).exists()]
        return [Evidence(ok=not missing, label=f"{len(moves) - len(missing)} files are in their new folders")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        return await _move_back(saved["moves"], box)


# -- what the assistant that works by itself needs: to look, to read and to write ---------------


def _size(count: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if count < 1024 or unit == "GB":
            return f"{count:.0f} {unit}" if unit == "B" else f"{count:.1f} {unit}"
        count /= 1024  # type: ignore[assignment]
    return f"{count} B"


class ListParams(Params):
    path: str
    # `*.pdf`, `report*`, `images`. Empty lists everything.
    pattern: str = ""
    # Also what lies in the folders below.
    deep: bool = False
    # size: the biggest files first. date: the newest first.
    sort: Literal["name", "size", "date"] = "name"


class FilesList(Tool[ListParams]):
    name = "files.list"
    risk = Risk.READ_ONLY
    summary = (
        "List what a folder holds: names, sizes and dates. `path` is a folder: a full path, or documents, "
        "desktop, downloads, pictures, home. `pattern` filters by name, like *.pdf, or images. `sort` size gives the "
        "biggest files first, and date the newest; with `deep` in all folders below."
    )
    params = ListParams
    offered = True
    brings = frozenset({"private"})

    def title(self, params: ListParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name or params.path)

    def scope(self, params: ListParams, box: Toolbox) -> Scope:
        return _scope(box, params.path, change=False)

    @staticmethod
    def _first(folder: Path, params: ListParams, box: Toolbox) -> list[Path]:
        """The biggest files, or the newest ones."""
        found = [
            (facts.st_size if params.sort == "size" else facts.st_mtime, path)
            for path, inside, facts in _around(box, [folder], _DEEP if params.deep else 1)
            if not inside and _wanted(path.name, params.pattern)
        ]
        return [path for _, path in heapq.nlargest(_TOP, found, key=lambda row: row[0])]

    def _entries(self, folder: Path, params: ListParams, box: Toolbox) -> list[Path]:
        found: list[Path] = []
        walk = [(folder, 0)]
        while walk and len(found) <= _LISTED * 4:
            here, depth = walk.pop(0)
            try:
                children = sorted(here.iterdir(), key=lambda child: (child.is_file(), child.name.casefold()))
            except OSError:
                continue
            for child in children:
                try:
                    box.places.never(child)
                except Forbidden:
                    continue
                if child.is_dir() and params.deep and depth < 2 and not child.is_symlink():
                    walk.append((child, depth + 1))
                if _wanted(child.name, params.pattern):
                    found.append(child)
        return found

    async def run(self, params: ListParams, box: Toolbox) -> Outcome:
        folder = box.places.locate(params.path)
        if not folder.is_dir():
            raise (
                ToolError(f"{folder} is a file, not a folder.")
                if folder.exists()
                else _missing(box, params.path, folder)
            )
        look = self._entries if params.sort == "name" else self._first
        found = await asyncio.to_thread(look, folder, params, box)
        lines = []
        for entry in found[:_LISTED]:
            try:
                facts = entry.stat()
            except OSError:
                continue
            name = str(entry.relative_to(folder))
            when = f"{datetime.fromtimestamp(facts.st_mtime):%Y-%m-%d %H:%M}"
            lines.append(f"{name}/" if entry.is_dir() else f"{name}  {_size(facts.st_size)}  {when}")
        more = f"\n… and {len(found) - _LISTED} more. Use `pattern` to narrow it." if len(found) > _LISTED else ""
        shown = "\n".join(lines) or "(nothing here)"
        if not lines and params.pattern:
            # Two real models looked for *.pdf among invoices that were text, and said that there were none.
            there = await asyncio.to_thread(self._entries, folder, params.model_copy(update={"pattern": ""}), box)
            names = ", ".join(path.name for path in there[:12])
            shown = f"Nothing here matches {params.pattern}." + (f" What is here: {names}." if names else "")
        return Outcome(
            summary=f"{len(found)} entries in {folder.name or folder}",
            # Names are not a text that was read: moving what is in Downloads must not turn into a question.
            # They are still shown to a model as material, since anybody can name a file.
            data={"path": str(folder), "count": len(found), "named_outside": _downloaded(box, folder)},
            told=f"{folder}\n{shown}{more}",
        )


class ReadParams(Params):
    path: str
    # The first line to read, from 1. A long file is read in parts.
    start: int = 1


class FilesRead(Tool[ReadParams]):
    name = "files.read"
    risk = Risk.READ_ONLY
    summary = (
        "Read what is in a file: text, code, CSV, JSON, PDF, Word, Excel or PowerPoint. Every question about what a "
        "file says, or how much is in it, begins here. A long file comes in parts: ask again with `start` set to the "
        "line it stopped at."
    )
    params = ReadParams
    offered = True
    brings = frozenset({"private"})

    def title(self, params: ReadParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: ReadParams, box: Toolbox) -> Scope:
        return looked_at(box, params.path)

    @staticmethod
    def _text(path: Path) -> str:
        if path.suffix.casefold() in office.READS:
            try:
                return office.read(path)
            except office.Unreadable as error:
                raise ToolError(str(error)) from error
        if path.suffix.casefold() == ".pdf":
            try:
                _, passages = documents.read(path)
            except documents.Unreadable as error:
                raise ToolError(str(error)) from error
            return "\n\n".join(passage.body for passage in passages)
        if path.stat().st_size > documents.MAX_BYTES * 4:
            raise ToolError(f"{path.name} is too large to read ({_size(path.stat().st_size)}).")
        raw = path.read_bytes()
        if b"\0" in raw[:4096]:
            raise ToolError(f"{path.name} is not a text file.")
        return raw.decode("utf-8-sig", errors="replace")

    async def run(self, params: ReadParams, box: Toolbox) -> Outcome:
        path = the_file(box, params.path)
        try:
            lines = (await asyncio.to_thread(self._text, path)).splitlines()
        except OSError as error:
            raise ToolError(f"{path.name} could not be read: {error.strerror or error}.") from error
        first = max(1, params.start)
        taken: list[str] = []
        size = 0
        for line in lines[first - 1 :]:
            if size + len(line) > READ_CHARS and taken:
                break
            taken.append(line[:READ_CHARS])
            size += len(line) + 1
        last = first + len(taken) - 1
        rest = f"[{len(lines) - last} more lines. Read on with start={last + 1}.]" if last < len(lines) else ""
        body = "\n".join(taken) if taken else "(the file is empty)" if not lines else "(no line there)"
        return Outcome(
            summary=f"Read {path.name}, lines {first} to {last} of {len(lines)}" if taken else f"{path.name} is empty",
            data={
                "path": str(path),
                "lines": len(lines),
                "foreign": _downloaded(box, path),
                "whole": first == 1 and last >= len(lines),
            },
            # What is read goes to a model, which may be a service: keys that sit in a file stay out of it.
            # Nothing but the text. A small model translated the words around it as well, and wrote them down with it.
            told=f"{redact(body)}\n\n{rest}" if rest else str(redact(body)),
        )


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _load(path: Path) -> tuple[str, str]:
    """The text of a file, and how its lines end. A change keeps the ends it had."""
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"{path.name} is not a text file, so it is left as it is.") from error
    return raw.replace("\r\n", "\n"), "\r\n" if "\r\n" in raw else "\n"


def _store(path: Path, text: str, ends: str) -> None:
    path.write_bytes(text.replace("\n", ends).encode("utf-8"))


def _keeps_what_is_hidden(name: str, before: str, after: str) -> None:
    """A key in a file is hidden from the model. Written back as it was read, the file would lose it."""
    if after.count(HIDDEN) > before.count(HIDDEN):
        raise ToolError(
            f"{name} holds a key or a password that was not shown to you, and this would write {HIDDEN} in its "
            "place. Use files.edit and leave that line out of both texts."
        )


class WriteParams(Params):
    # A file of code is longer than a sentence.
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=200_000)

    path: str
    text: str
    # create: a new file, and nothing happens if one is there. replace: the whole content. append: at the end.
    mode: Literal["create", "replace", "append"] = "create"


class FilesWrite(Tool[WriteParams]):
    name = "files.write"
    risk = Risk.SENSITIVE
    spreads = "files"
    summary = (
        "Make a file with this text in it: notes.txt, script.py, index.html. For Word name it like letter.docx (# for "
        "a heading, ** for bold), and for Excel table.xlsx, with the text as rows of CSV. mode create is for a new "
        "file and refuses to touch one you have not read; replace rewrites the whole file; append adds at its end. "
        "Folders on the way are made. To change a few lines of a file that is there, use files.edit."
    )
    params = WriteParams
    offered = True

    def title(self, params: WriteParams, box: Toolbox, language: Language) -> str:
        key = self.name if params.mode == "create" else f"{self.name}.{params.mode}"
        return say(key, language, name=Path(params.path).name)

    def scope(self, params: WriteParams, box: Toolbox) -> Scope:
        return _scope(box, params.path)

    def adds(self, params: WriteParams, box: Toolbox) -> bool:
        path = box.places.locate(params.path, change=True)
        return params.mode == "create" and path.suffix[1:].casefold() in _TO_READ and not path.exists()

    async def satisfied(self, params: WriteParams, box: Toolbox) -> Outcome | None:
        path = box.places.locate(params.path, change=True)
        if params.mode == "append" or not path.is_file():
            return None
        try:
            same = path.read_text(encoding="utf-8") == params.text
        except (OSError, UnicodeDecodeError):
            return None
        return Outcome(summary=f"{path.name} already says this", data={"path": str(path)}) if same else None

    async def run(self, params: WriteParams, box: Toolbox) -> Outcome:
        path = box.places.locate(params.path, change=True)
        if path.is_dir():
            raise ToolError(f"{path} is a folder.")
        if path.suffix.casefold() in office.WRITES:
            return await self._for_office(path, params)
        if path.suffix[1:].casefold() in _NO_TEXT:
            raise ToolError(
                f"This writes text, and a {path.suffix} file is not text. Use .docx for a document, .xlsx or .csv for "
                "a table, .html for a page, or .txt."
            )
        text, ends = params.text.replace("\r\n", "\n"), str(os.linesep)
        before: str | None = None
        if path.exists():
            if params.mode == "create":
                raise ToolError(
                    f"{path.name} already exists. Read it first, then use mode replace or append, or choose another name."
                )
            before, ends = _load(path)
        after = (before or "") + text if params.mode == "append" else text
        if before is not None and params.mode == "replace":
            _keeps_what_is_hidden(path.name, before, after)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(_store, path, after, ends)
        made = "Created" if before is None else "Added to" if params.mode == "append" else "Rewrote"
        return Outcome(
            summary=f"{made} {path.name} ({len(after.splitlines())} lines)",
            data={"path": str(path), "lines": len(after.splitlines())},
            told=f"{made} {path} ({len(after.splitlines())} lines, {_size(len(after.encode()))}).",
            undo={"path": str(path), "before": before, "after": _digest(after)},
        )

    @staticmethod
    async def _for_office(path: Path, params: WriteParams) -> Outcome:
        """A letter for Word or a table for Excel. Of one that somebody else made, the looks would be lost."""
        before, text = None, params.text
        if path.exists():
            if params.mode == "create" or not office.ours(path):
                raise ToolError(f"{path.name} already exists, and it is not written over. Choose another name.")
            before = path.read_bytes()
            if params.mode == "append":
                text = (
                    f"{office.read(path)}\n\n{text}"
                    if path.suffix.casefold() == ".docx"
                    else f"{office.read(path)}\n{text}"
                )
        raw = await asyncio.to_thread(office.write, path, text)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, raw)
        made = "Created" if before is None else "Rewrote"
        return Outcome(
            summary=f"{made} {path.name}",
            data={"path": str(path), "raw": hashlib.sha256(raw).hexdigest()},
            told=f"{made} {path} ({_size(len(raw))}).",
            undo={
                "path": str(path),
                "raw": base64.b64encode(before).decode() if before else "",
                "after": hashlib.sha256(raw).hexdigest(),
            },
        )

    async def verify(self, params: WriteParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path, text = Path(outcome.data["path"]), params.text.replace("\r\n", "\n")
        if "raw" in outcome.data:
            there = path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == outcome.data["raw"]
            return [
                Evidence(ok=there, label=f"{path.name} holds what was written" if there else f"{path.name} differs")
            ]
        try:
            written, _ = _load(path)
        except ToolError:
            return [Evidence(ok=False, label=f"{path.name} is not there")]
        kept = written.endswith(text) if params.mode == "append" else written == text
        return [Evidence(ok=kept, label=f"{path.name} holds what was written" if kept else f"{path.name} differs")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        return _taken_back(box.places.locate(saved["path"], change=True), saved)


def _taken_back(path: Path, saved: dict[str, Any]) -> Outcome:
    """The file as it was before a write or an edit, if nobody has changed it since."""
    if not path.is_file():
        raise ToolError(f"{path.name} was changed since, so it stays as it is.")
    if "raw" in saved:
        if hashlib.sha256(path.read_bytes()).hexdigest() != saved["after"]:
            raise ToolError(f"{path.name} was changed since, so it stays as it is.")
        if not saved["raw"]:
            path.unlink()
            return Outcome(summary=f"Removed {path.name}")
        path.write_bytes(base64.b64decode(saved["raw"]))
        return Outcome(summary=f"{path.name} is as it was")
    text, ends = _load(path)
    if _digest(text) != saved["after"]:
        raise ToolError(f"{path.name} was changed since, so it stays as it is.")
    if saved["before"] is None:
        path.unlink()
        return Outcome(summary=f"Removed {path.name}")
    _store(path, saved["before"], ends)
    return Outcome(summary=f"{path.name} is as it was")


class EditParams(Params):
    model_config = ConfigDict(frozen=True, extra="forbid", str_max_length=100_000)

    path: str
    # The exact text that is there now, with enough of what stands around it to be the only one. Empty puts the new
    # text at the end of the file.
    old: str
    # What takes its place. Empty takes the old text out.
    new: str


class FilesEdit(Tool[EditParams]):
    name = "files.edit"
    risk = Risk.SENSITIVE
    spreads = "files"
    summary = (
        "Change one place in a text file: `old` is the exact text that is there now, copied from what you read, "
        "and `new` takes its place. With `old` empty, `new` is added at the end. The rest of the file stays as it is."
    )
    params = EditParams
    offered = True

    def title(self, params: EditParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: EditParams, box: Toolbox) -> Scope:
        return _scope(box, params.path)

    @staticmethod
    def _texts(params: EditParams) -> tuple[str, str]:
        return params.old.replace("\r\n", "\n"), params.new.replace("\r\n", "\n")

    async def satisfied(self, params: EditParams, box: Toolbox) -> Outcome | None:
        path, (old, new) = box.places.locate(params.path, change=True), self._texts(params)
        if not path.is_file():
            return None
        try:
            text, _ = _load(path)
        except ToolError:
            return None
        if old in text or len(new.strip()) < 3 or new not in text:
            return None
        return Outcome(summary=f"{path.name} already says this", data={"path": str(path)})

    async def run(self, params: EditParams, box: Toolbox) -> Outcome:
        path, (old, new) = box.places.locate(params.path, change=True), self._texts(params)
        if not path.is_file():
            raise _missing(box, params.path, path)
        before, ends = _load(path)
        found = before.count(old) if old else 1
        if not found:
            raise ToolError(f"That text is not in {path.name}.{_closest(before, old)}")
        if found > 1:
            raise ToolError(
                f"That text is in {path.name} {found} times. Send more of the lines around the one you mean."
            )
        if old == new:
            raise ToolError("The old and the new text are the same, so nothing would change.")
        if old:
            place, after = before.index(old), before.replace(old, new)
        else:
            # At the end, on a line of its own.
            place, after = len(before), before + ("" if not before or before.endswith("\n") else "\n") + new
        _keeps_what_is_hidden(path.name, before, after)
        await asyncio.to_thread(_store, path, after, ends)
        line = after[:place].count("\n") + 1
        return Outcome(
            summary=f"Changed {path.name} at line {line}",
            data={"path": str(path), "after": _digest(after)},
            told=f"Changed {path} at line {line}. It has {len(after.splitlines())} lines now.",
            undo={"path": str(path), "before": before, "after": _digest(after)},
        )

    async def verify(self, params: EditParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path = Path(outcome.data["path"])
        if "after" not in outcome.data:
            return []
        try:
            kept = _digest(_load(path)[0]) == outcome.data["after"]
        except ToolError:
            kept = False
        return [Evidence(ok=kept, label=f"{path.name} holds the change" if kept else f"{path.name} differs")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        return _taken_back(box.places.locate(saved["path"], change=True), saved)


def _closest(text: str, wanted: str) -> str:
    """The lines of the file that come nearest, as they are, so the next try can copy them."""
    lines, size = text.splitlines(), max(1, len(wanted.strip("\n").splitlines()))
    places = range(0, max(1, min(len(lines), 4000) - size + 1))
    best = max(places, key=lambda at: fuzz.ratio("\n".join(lines[at : at + size]), wanted), default=0)
    near = "\n".join(lines[best : best + size])
    if fuzz.ratio(near, wanted) < 60:
        return " Read the file and copy the lines exactly."
    return f" The nearest lines are {best + 1} to {best + size}, exactly:\n{redact(near)[:1500]}"


class CopyParams(Params):
    path: str
    destination: str
    # With a folder as `path`: only these files in it.
    only: str = ""
    # Into one .zip file.
    zip: bool = False


class FilesCopy(Tool[CopyParams]):
    name = "files.copy"
    risk = Risk.SENSITIVE
    spreads = "files"
    summary = (
        "Copy a file or folder. `destination` is the folder it goes to, like Desktop, and the copy keeps its name. "
        "Write a new name after the folder only if the user gave one. `only` takes many files, as in files.move. "
        "`zip` true packs it all into one .zip file there."
    )
    params = CopyParams
    offered = True
    limit = 300.0

    def title(self, params: CopyParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name, place=params.destination)

    def scope(self, params: CopyParams, box: Toolbox) -> Scope:
        destination = _where_to(box, params.path, params.destination)
        scope = _scope(box, params.path, destination)
        if scope.forbidden:
            return scope
        # Reading the original changes nothing: only where the copy lands decides whether it is asked.
        try:
            landing = box.places.locate(destination, change=True)
        except Forbidden as error:
            return scope.model_copy(update={"forbidden": str(error)})
        return scope.model_copy(update={"outside": not box.places.own(landing), "within": _within(box, landing)})

    async def run(self, params: CopyParams, box: Toolbox) -> Outcome:
        origin = box.places.locate(params.path)
        place = box.places.locate(_where_to(box, params.path, params.destination), change=True)
        chosen = _chosen(box, params.path, origin, params.only)
        if params.zip or (place.suffix.casefold() == ".zip" and origin.suffix.casefold() != ".zip"):
            target = _free(place if place.suffix.casefold() == ".zip" else place / f"{origin.stem}.zip")
            target.parent.mkdir(parents=True, exist_ok=True)
            count = await asyncio.to_thread(_pack, box, chosen, target)
            size = _size(target.stat().st_size)
            return Outcome(
                summary=f"Packed {count} files into {target.name}",
                data={"from": str(origin), "to": str(target), "count": count},
                told=f"Packed {count} files into {target} ({size}).",
                undo={"paths": [str(target)]},
            )
        if chosen == [origin] and origin in (place, *place.parents):
            raise ToolError("A folder cannot be copied inside itself.")
        if params.only and not place.is_dir():
            place.mkdir(parents=True, exist_ok=True)
        copies = []
        for path in chosen:
            target = _landing(path, place)
            target.parent.mkdir(parents=True, exist_ok=True)
            copy = shutil.copytree if path.is_dir() else shutil.copy2
            try:
                await asyncio.to_thread(copy, str(path), str(target))
            except OSError as error:
                raise ToolError(f"{path.name} could not be copied: {error.strerror or error}.") from error
            copies.append([str(path), str(target)])
        return Outcome(
            summary=f"Copied to {copies[0][1]}" if len(copies) == 1 else f"Copied {len(copies)} files to {place}",
            data={"from": copies[0][0], "to": copies[0][1], "count": len(copies)},
            told=_told_many("Copied", copies, place) if params.only else "",
            undo={"paths": [target for _, target in copies]},
        )

    async def verify(self, params: CopyParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        copies = [Path(path) for path in outcome.undo["paths"]] if outcome.undo else []
        there = all(path.exists() for path in copies) and Path(outcome.data["from"]).exists()
        if len(copies) == 1:
            return [Evidence(ok=there, label=f"{copies[0].name} is there, and the original too")]
        return [Evidence(ok=there, label=f"{len(copies)} copies are there")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        # A copy made before 0.7 was written down as one path.
        paths = [box.places.locate(path, change=True) for path in saved.get("paths") or [saved["path"]]]
        there = [path for path in paths if path.exists()]
        if not there:
            raise ToolError("The copy is no longer there.")
        for path in there:
            await asyncio.to_thread(send2trash, str(path))
        name = f"The copy {there[0].name} is" if len(there) == 1 else f"The {len(there)} copies are"
        return Outcome(summary=f"{name} in the recycle bin")
