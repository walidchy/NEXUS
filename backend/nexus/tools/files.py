"""Files in the user's own folders. Every change can be undone, and nothing is ever replaced unseen.

Outside those folders a change is shown first, whatever the access level. The folders of the system,
and every place that can hold keys, stay closed.
"""

import asyncio
import fnmatch
import hashlib
import os
import shutil
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ConfigDict, Field
from rapidfuzz import fuzz
from send2trash import send2trash

from nexus.application.say import say
from nexus.domain.clock import now
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure import documents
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
# A file that is still being written keeps one of these until it is complete.
_UNFINISHED = frozenset({"crdownload", "part", "partial", "tmp", "download"})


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
    )


def _downloaded(box: Toolbox, path: Path) -> bool:
    """Whether a file came from outside: it lies where the browser puts what it fetches."""
    downloads = box.places.home / "Downloads"
    return path == downloads or downloads in path.parents


def _missing(box: Toolbox, said: str, path: Path) -> ToolError:
    """Not there. If the name exists somewhere near, the error says where, so the next try is the right one."""
    near = [str(found) for found in box.places.named(said) if found != path]
    return ToolError(
        f"{path} does not exist." + (f" Did you mean {' or '.join(near[:3])}?" if near else ""), absent=True
    )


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
    summary = "Search the folders the user added to NEXUS, by file name and by content."
    brings = frozenset({"private"})
    params = FindParams
    offered = True

    def title(self, params: FindParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, text=params.text)

    def scope(self, params: FindParams, box: Toolbox) -> Scope:
        return Scope(key="knowledge", label="The folders you added")

    async def run(self, params: FindParams, box: Toolbox) -> Outcome:
        found = await box.knowledge.search(params.text, limit=8)
        if not found:
            raise ToolError(
                f"Nothing matches “{params.text}” in your folders.",
                hint="add-folder" if box.knowledge.empty() else None,
            )
        names = list(dict.fromkeys(row["title"] for row in found))
        fact = Fact(key="fact.found", values={"count": len(found), "names": ", ".join(names[:3])})
        return Outcome(
            summary=f"{len(found)} passages in {len(names)} files",
            facts=[fact],
            data={"passages": found},
        )


class FolderParams(Params):
    name: str
    place: str = "documents"


class FilesFolder(Tool[FolderParams]):
    name = "files.folder"
    risk = Risk.SENSITIVE
    summary = (
        "Create an empty folder (for a file, use files.write). "
        "`place` is the folder it goes in: a path, or documents, desktop, downloads."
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
        return Scope(key=f"files:{path.parent}", label=str(path), outside=not box.places.own(path))

    async def satisfied(self, params: FolderParams, box: Toolbox) -> Outcome | None:
        path = self._path(params, box)
        return Outcome(summary=f"{path} already exists", data={"path": str(path)}) if path.is_dir() else None

    async def run(self, params: FolderParams, box: Toolbox) -> Outcome:
        path = self._path(params, box)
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
        return box.places.home / "Documents" / "NEXUS" / f"{now().astimezone():%Y-%m-%d}.md"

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
    destination: str


class FilesMove(Tool[MoveParams]):
    name = "files.move"
    risk = Risk.SENSITIVE
    summary = "Move or rename one file or folder. An existing file is never replaced."
    params = MoveParams
    offered = True

    def title(self, params: MoveParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name, place=params.destination)

    def scope(self, params: MoveParams, box: Toolbox) -> Scope:
        return _scope(box, params.path, params.destination)

    async def run(self, params: MoveParams, box: Toolbox) -> Outcome:
        origin = box.places.locate(params.path, change=True)
        place = box.places.locate(params.destination, change=True)
        if not origin.exists():
            raise _missing(box, params.path, origin)
        if origin in (place, *place.parents):
            raise ToolError("A folder cannot be moved inside itself.")
        target = _free(place / origin.name if place.is_dir() else place)
        target.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.move, str(origin), str(target))
        return Outcome(
            summary=f"Moved to {target}",
            data={"from": str(origin), "to": str(target)},
            undo={"moves": [[str(origin), str(target)]]},
        )

    async def verify(self, params: MoveParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        moved = Path(outcome.data["to"]).exists() and not Path(outcome.data["from"]).exists()
        return [Evidence(ok=moved, label=f"{Path(outcome.data['to']).name} is in its new place")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        return await _move_back(saved["moves"], box)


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
    # `*.pdf`, `report*`. Empty lists everything.
    pattern: str = ""
    # Also what lies in the folders below, three levels deep.
    deep: bool = False


class FilesList(Tool[ListParams]):
    name = "files.list"
    risk = Risk.READ_ONLY
    summary = (
        "List what a folder holds: names, sizes and dates. `path` is a folder: a full path, or documents, "
        "desktop, downloads, pictures, home. `pattern` filters by name, like *.pdf."
    )
    params = ListParams
    offered = True
    brings = frozenset({"private"})

    def title(self, params: ListParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name or params.path)

    def scope(self, params: ListParams, box: Toolbox) -> Scope:
        return _scope(box, params.path, change=False)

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
                if not params.pattern or fnmatch.fnmatch(child.name.casefold(), params.pattern.casefold()):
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
        found = await asyncio.to_thread(self._entries, folder, params, box)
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
        shown = "\n".join(lines) or "(nothing here)" if not params.pattern else "\n".join(lines) or "(no match)"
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
        "Read a text file, code, CSV, JSON or PDF. A long file comes in parts: "
        "ask again with `start` set to the line it stopped at."
    )
    params = ReadParams
    offered = True
    brings = frozenset({"private"})

    def title(self, params: ReadParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: ReadParams, box: Toolbox) -> Scope:
        return _scope(box, params.path, change=False)

    @staticmethod
    def _text(path: Path) -> str:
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
        path = box.places.locate(params.path)
        if (
            not path.exists()
            and len(near := [found for found in box.places.named(params.path) if found.is_file()]) == 1
        ):
            # "notes.txt", said without its folder, when there is exactly one such file.
            path = near[0]
        if not path.is_file():
            raise (
                ToolError(f"{path} is a folder. Use files.list.") if path.is_dir() else _missing(box, params.path, path)
            )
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
        rest = f"\n[{len(lines) - last} more lines. Read on with start={last + 1}.]" if last < len(lines) else ""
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
            told=f"{path} (lines {first}-{last} of {len(lines)})\n{redact(body)}{rest}",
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
    summary = (
        "Write text into a file. mode create makes a new file and refuses to touch one you have not read; "
        "replace rewrites the whole file; append adds at its end. Folders on the way are made. "
        "To change a few lines of a file that is there, use files.edit."
    )
    params = WriteParams
    offered = True

    def title(self, params: WriteParams, box: Toolbox, language: Language) -> str:
        key = self.name if params.mode == "create" else f"{self.name}.{params.mode}"
        return say(key, language, name=Path(params.path).name)

    def scope(self, params: WriteParams, box: Toolbox) -> Scope:
        return _scope(box, params.path)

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

    async def verify(self, params: WriteParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        path, text = Path(outcome.data["path"]), params.text.replace("\r\n", "\n")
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
    # The exact text that is there now, with enough of what stands around it to be the only one.
    old: str = Field(min_length=1)
    # What takes its place. Empty takes the old text out.
    new: str


class FilesEdit(Tool[EditParams]):
    name = "files.edit"
    risk = Risk.SENSITIVE
    summary = (
        "Change one place in a text file: `old` is the exact text that is there now, copied from what you read, "
        "and `new` takes its place. The rest of the file stays as it is. Use it for corrections."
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
        found = before.count(old)
        if not found:
            raise ToolError(f"That text is not in {path.name}.{_closest(before, old)}")
        if found > 1:
            raise ToolError(
                f"That text is in {path.name} {found} times. Send more of the lines around the one you mean."
            )
        if old == new:
            raise ToolError("The old and the new text are the same, so nothing would change.")
        after = before.replace(old, new)
        _keeps_what_is_hidden(path.name, before, after)
        await asyncio.to_thread(_store, path, after, ends)
        line = before[: before.index(old)].count("\n") + 1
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


class FilesCopy(Tool[CopyParams]):
    name = "files.copy"
    risk = Risk.SENSITIVE
    summary = "Copy one file or folder. `destination` is a folder or a new name. Nothing is ever replaced."
    params = CopyParams
    offered = True
    limit = 300.0

    def title(self, params: CopyParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name, place=params.destination)

    def scope(self, params: CopyParams, box: Toolbox) -> Scope:
        scope = _scope(box, params.path, params.destination)
        if scope.forbidden:
            return scope
        # Reading the original changes nothing: only where the copy lands decides whether it is asked.
        try:
            landing = box.places.locate(params.destination, change=True)
        except Forbidden as error:
            return scope.model_copy(update={"forbidden": str(error)})
        return scope.model_copy(update={"outside": not box.places.own(landing)})

    async def run(self, params: CopyParams, box: Toolbox) -> Outcome:
        origin = box.places.locate(params.path)
        place = box.places.locate(params.destination, change=True)
        if not origin.exists():
            raise _missing(box, params.path, origin)
        if origin in (place, *place.parents):
            raise ToolError("A folder cannot be copied inside itself.")
        target = _free(place / origin.name if place.is_dir() else place)
        target.parent.mkdir(parents=True, exist_ok=True)
        copy = shutil.copytree if origin.is_dir() else shutil.copy2
        try:
            await asyncio.to_thread(copy, str(origin), str(target))
        except OSError as error:
            raise ToolError(f"{origin.name} could not be copied: {error.strerror or error}.") from error
        return Outcome(
            summary=f"Copied to {target}",
            data={"from": str(origin), "to": str(target)},
            undo={"path": str(target)},
        )

    async def verify(self, params: CopyParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        there = Path(outcome.data["to"]).exists() and Path(outcome.data["from"]).exists()
        return [Evidence(ok=there, label=f"{Path(outcome.data['to']).name} is there, and the original too")]

    async def undo(self, saved: dict[str, Any], box: Toolbox) -> Outcome:
        path = box.places.locate(saved["path"], change=True)
        if not path.exists():
            raise ToolError("The copy is no longer there.")
        await asyncio.to_thread(send2trash, str(path))
        return Outcome(summary=f"The copy {path.name} is in the recycle bin")
