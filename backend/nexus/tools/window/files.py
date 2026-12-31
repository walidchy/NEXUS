"""Where a file goes that a program saves, and whether it has come there."""

import glob
import re
import time
from itertools import count
from pathlib import Path

from nexus.domain.language.text import fold, keys
from nexus.tools.base import Toolbox

_FOLDERS = {
    "desktop": "Desktop",
    "bureau": "Desktop",
    "documents": "Documents",
    "downloads": "Downloads",
    "telechargements": "Downloads",
    "pictures": "Pictures",
    "images": "Pictures",
}


def folder_in(asked: str) -> str:
    """The folder that a request names for a file: “save it on my desktop”."""
    said = keys(asked)
    return next((folder for word, folder in _FOLDERS.items() if word in said), "")


def place(said: str, asked: str, box: Toolbox) -> Path:
    """A place for a file, from what a model writes. A name alone would go into whatever folder the dialog happens to
    show, and nobody could say where it is."""
    name = said.strip().strip("\"'“”") or "name.txt"
    if not re.search(r"[\\/]", name):
        name = f"{folder_in(asked) or 'Documents'}/{name}"
    file, home = box.places.locate(name, change=True), box.places.home
    if home not in file.parents or len(file.relative_to(home).parts) < 2:
        return file
    # “Bureau/list.txt” is meant for the desktop, and the desktop may be one that OneDrive keeps.
    first, *rest = file.relative_to(home).parts
    folder = first if (home / first).is_dir() else _FOLDERS.get(fold(first), first)
    return box.places.locate(str((box.hands.folder(folder, home) or home / folder).joinpath(*rest)), change=True)


def there(file: Path) -> Path | None:
    """This file, or one that a program has given an ending: “list” becomes “list.txt”."""
    return file if file.is_file() else next(iter(sorted(file.parent.glob(f"{glob.escape(file.name)}.*"))), None)


def free(file: Path) -> Path:
    """The first name like this one that is not taken: “list (2).txt”."""
    return next(name for number in count(2) if not there(name := file.with_stem(f"{file.stem} ({number})")))


def _otherwise(file: Path) -> Path | None:
    """The newest one that is called like it but for the ending. TextEdit makes “list.rtf” of “list.txt”, and does not ask."""
    alike = [one for one in file.parent.glob(f"{glob.escape(file.stem)}.*") if one.is_file()]
    return max(alike, key=lambda one: one.stat().st_mtime, default=None)


def comes(file: Path, began: float, seconds: float) -> Path | None:
    """The file that a program was told to save, once it is in its place."""
    until = time.monotonic() + seconds
    while True:
        found = there(file) or _otherwise(file)
        # The clock of a disk may be coarser than that of the computer.
        if found and found.stat().st_mtime >= began - 2:
            return found
        if time.monotonic() >= until:
            return None
        time.sleep(0.1)
