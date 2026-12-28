"""The folders somebody opened in a code editor lately: that is where their projects are, and nobody has to say so.

VS Code and the editors made from it keep that list in files of their own. Nothing else of them is read, nothing is
changed, and what is found stays on this computer.
"""

import contextlib
import json
import os
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

_EDITORS = ("Code", "Cursor", "Windsurf", "VSCodium", "Code - Insiders")
_LIST = "history.recentlyOpenedPathsList"


def _settings_of_programs() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def opened_lately(programs: Path | None = None, limit: int = 30) -> list[tuple[Path, float]]:
    """Folders with the moment they were last open, the latest first. A moment nobody wrote down is 0."""
    found: dict[Path, float] = {}
    for editor in _EDITORS:
        user = (programs or _settings_of_programs()) / editor / "User"
        for address, at in (*_workspaces(user / "workspaceStorage"), *_listed(user / "globalStorage" / "state.vscdb")):
            if folder := _folder(address):
                found[folder] = max(found.get(folder, 0.0), at)
    return sorted(found.items(), key=lambda item: -item[1])[:limit]


def _workspaces(store: Path) -> Iterator[tuple[str, float]]:
    """Every folder has a place of its own there, and what lies in it changes while the folder is open."""
    for about in store.glob("*/workspace.json"):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            said = json.loads(about.read_text(encoding="utf-8"))
            state = about.with_name("state.vscdb")
            yield (
                str(said.get("folder") or said.get("workspace") or ""),
                (state if state.is_file() else about).stat().st_mtime,
            )


def _listed(state: Path) -> Iterator[tuple[str, float]]:
    """The list behind “Open recent”."""
    if not state.is_file():
        return
    with contextlib.suppress(sqlite3.Error, ValueError, TypeError, AttributeError):
        # Read as it lies there: the editor may be running, and is not made to wait.
        database = sqlite3.connect(f"{state.as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            row = database.execute("SELECT value FROM ItemTable WHERE key = ?", (_LIST,)).fetchone()
        finally:
            database.close()
        for entry in json.loads(row[0])["entries"] if row else []:
            yield str(entry.get("folderUri") or (entry.get("workspace") or {}).get("configPath") or ""), 0.0


def _folder(address: str) -> Path | None:
    """A folder of this computer. One on a server, or inside a Linux of its own, is somewhere else."""
    parts = urlsplit(address)
    if parts.scheme != "file" or parts.netloc:
        return None
    try:
        path = Path(url2pathname(unquote(parts.path))).resolve()
        folder = path.parent if path.suffix == ".code-workspace" else path
        return folder if folder.is_dir() else None
    except (OSError, ValueError):
        return None
