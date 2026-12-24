"""Files in the places the user gave NEXUS. Every change can be undone."""

import asyncio
import shutil
import time
from collections import Counter
from pathlib import Path
from typing import Any

from send2trash import send2trash

from nexus.application.say import say
from nexus.domain.clock import now
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError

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


def _scope(box: Toolbox, *said: str) -> Scope:
    try:
        paths = [box.places.resolve(path) for path in said]
    except Forbidden as error:
        return Scope(key="files:" + "|".join(said), label=", ".join(said), forbidden=str(error))
    folders = sorted({str(path if path.is_dir() else path.parent) for path in paths})
    return Scope(key="files:" + "|".join(folders), label=", ".join(str(path) for path in paths))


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
    summary = "Search the indexed folders by name and content."
    params = FindParams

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
    summary = "Create a folder."
    params = FolderParams

    def _path(self, params: FolderParams, box: Toolbox) -> Path:
        if any(char in params.name for char in '<>:"/\\|?*') or params.name.strip(". ") == "":
            raise Forbidden("This name cannot be used for a folder.")
        return box.places.resolve(str(box.places.resolve(params.place) / params.name.strip()))

    def title(self, params: FolderParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.name)

    def scope(self, params: FolderParams, box: Toolbox) -> Scope:
        try:
            path = self._path(params, box)
        except Forbidden as error:
            return Scope(key=f"files:{params.place}", label=params.name, forbidden=str(error))
        return Scope(key=f"files:{path.parent}", label=str(path))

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
        path = box.places.resolve(saved["path"])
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
        path = box.places.resolve(saved["path"])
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
    summary = "Move one file or folder. An existing file is never replaced."
    params = MoveParams

    def title(self, params: MoveParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name, place=params.destination)

    def scope(self, params: MoveParams, box: Toolbox) -> Scope:
        return _scope(box, params.path, params.destination)

    async def run(self, params: MoveParams, box: Toolbox) -> Outcome:
        origin, place = box.places.resolve(params.path), box.places.resolve(params.destination)
        if not origin.exists():
            raise ToolError(f"{origin} does not exist.")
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
        source, home = box.places.resolve(target), box.places.resolve(origin)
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

    def title(self, params: TrashParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=Path(params.path).name)

    def scope(self, params: TrashParams, box: Toolbox) -> Scope:
        scope = _scope(box, params.path)
        if scope.forbidden is None and box.places.resolve(params.path) in (
            *box.places.roots,
            box.places.home,
        ):
            return scope.model_copy(update={"forbidden": "NEXUS does not remove a whole personal folder"})
        # One permission covers one file, never the folder around it.
        return scope.model_copy(update={"key": f"trash:{scope.label}"})

    async def run(self, params: TrashParams, box: Toolbox) -> Outcome:
        path = box.places.resolve(params.path)
        if not path.exists():
            raise ToolError(f"{path} does not exist.")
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
        folder = box.places.resolve(params.path)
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
            loose, folder = self.plan(params, box), box.places.resolve(params.path)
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
        folder, moves = box.places.resolve(params.path), []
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
