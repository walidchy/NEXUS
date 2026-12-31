"""Which files NEXUS may touch. Every path from a sentence passes through here."""

import os
import re
from pathlib import Path

from nexus.domain.language.text import fold
from nexus.infrastructure.detect import MANIFESTS
from nexus.infrastructure.folders import USUAL, usual_folders

# Folders that hold keys, sessions or other programs' data.
_PRIVATE = {
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
    ".docker",
    ".password-store",
    ".git",
    "appdata",
    ".mozilla",
    ".config",
    ".local",
    "keychains",
    "library",
}
_SECRET_NAME = re.compile(
    r"(?i)^(\.env(\..+)?|.*\.(pem|key|p12|pfx|kdbx|keystore|jks|ppk)|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|"
    r"credentials(\..+)?|secrets?(\..+)?|\.netrc|\.pgpass|\.npmrc|\.pypirc)$"
)
_DEVICE = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")
# Folders of keys, wherever they lie. The rest of `_PRIVATE` is program data, at the top of the user's folder.
_KEYS = frozenset({".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".git"})
# What these folders are called where the computer speaks French.
_IN_FRENCH = {"bureau": "desktop", "telechargements": "downloads", "images": "pictures", "musique": "music"}
_SYSTEM_POSIX = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64", "/proc", "/sbin", "/sys", "/usr", "/var")
_SYSTEM_MAC = ("/System", "/Library", "/private", "/Applications")
# What lasts for a moment lies among the folders of macOS, and belongs to the user all the same.
_FOR_A_MOMENT = ("/private/tmp", "/private/var/folders")
# The files of iCloud Drive lie among the data of the programs.
_ICLOUD = ["library", "mobile documents"]


def _system_folders() -> list[Path]:
    """Where the operating system and installed programs live. NEXUS reads there and never writes."""
    if os.name == "nt":
        named = [os.environ.get(name) for name in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")]
        return [Path(folder) for folder in named if folder]
    return [Path(folder) for folder in (*_SYSTEM_POSIX, *_SYSTEM_MAC)]


def _of_the_system(path: Path) -> bool:
    if any(Path(folder) in path.parents for folder in _FOR_A_MOMENT):
        return False
    return any(path == folder or folder in path.parents for folder in _system_folders())


class Forbidden(Exception):
    """A place NEXUS never touches, whoever asks."""


def is_secret(path: Path) -> bool:
    return bool(_SECRET_NAME.match(path.name))


class Places:
    """The user's own folders, plus the ones added in settings, and where the projects are."""

    def __init__(
        self,
        roots: list[Path],
        home: Path | None = None,
        data: Path | None = None,
        projects: list[Path] | None = None,
    ) -> None:
        self.home = (home or Path.home()).resolve()
        self._data = data.resolve() if data else None
        # The desktop that is on the screen, which may be one that OneDrive keeps.
        self.folders = usual_folders(self.home)
        self._projects = [path.resolve() for path in projects or []]
        self.roots = [path.resolve() for path in (*self.folders.values(), *roots)] + self._projects

    def known(self, name: str) -> Path | None:
        """`downloads`, `documents`… as used in a sentence."""
        return self.home if name == "home" else self.folders.get(name)

    @property
    def moved(self) -> dict[str, Path]:
        """The usual folders that are not where their names say: `Desktop`, and where it is."""
        return {USUAL[name]: place for name, place in self.folders.items() if place != self.home / USUAL[name]}

    def resolve(self, said: str) -> Path:
        """Turn what was said into a real path, following links, then check that it is allowed."""
        text = said.strip().strip("\"'")
        if "\0" in text or text.startswith(("\\\\", "//")):
            raise Forbidden("Network and device paths are not supported.")
        named = self.known(text.casefold())
        path = self._as_it_is(named or self._from(self.home, Path(text).expanduser()))
        # `name.txt:stream` hides data beside a file on Windows, and `CON` is a device.
        if any(":" in part for part in path.parts[1:]) or any(_DEVICE.match(part) for part in path.parts):
            raise Forbidden("This name is reserved by the system.")
        # realpath follows every link, so a link inside Documents cannot lead outside of it.
        real = Path(os.path.realpath(path))
        self.check(real)
        return real

    def locate(self, said: str, base: Path | None = None, change: bool = False) -> Path:
        """A real path anywhere on this computer, for the tools of the assistant that works by itself.

        The places that are never touched stay closed whatever the access level: folders of keys, files
        that hold secrets, other programs' data, and NEXUS's own records. `change` also closes the folders
        of the system. Whether the place is the user's own is a separate question: see `own`.
        """
        text = said.strip().strip("\"'")
        if not text:
            raise Forbidden("A path is needed.")
        if "\0" in text or text.startswith(("\\\\", "//")):
            raise Forbidden("Network and device paths are not supported.")
        path = self.known(text.casefold()) or self._from(base, Path(os.path.expandvars(text)).expanduser())
        path = self._as_it_is(path)
        if any(":" in part for part in path.parts[1:]) or any(_DEVICE.match(part) for part in path.parts):
            raise Forbidden("This name is reserved by the system.")
        real = Path(os.path.realpath(self._meant(path)))
        self.never(real)
        if change and _of_the_system(real):
            raise Forbidden("This is a folder of the system.")
        return real

    def _from(self, base: Path | None, path: Path) -> Path:
        return path if path.is_absolute() else (base or self.home) / path

    def _as_it_is(self, path: Path) -> Path:
        """`Desktop/list.txt` on the desktop that is on the screen, and `Bureau/list.txt` as well. Something that is there
        under the very name that was said is what was meant."""
        if self.home not in path.parents:
            return path
        first, *rest = path.relative_to(self.home).parts
        name = fold(first)
        place = self.folders.get(_IN_FRENCH.get(name, name))
        if place is None or place == self.home / first or (rest and path.exists()):
            return path
        if name in _IN_FRENCH and (self.home / first).exists():
            return path
        return place.joinpath(*rest)

    def _meant(self, path: Path) -> Path:
        """`/home/user/Desktop/a.txt` from a model that guessed where the user's folder is: the real Desktop.

        Only a path that leads nowhere is read this way: under the folder where users' folders live, through
        a folder that does not exist, to one of the folders every user has.
        """
        parts = path.parts
        guessed = len(parts) > 2 and parts[1].casefold() in {"home", "users"} and not self.own(path)
        if not guessed or path.exists() or path.parent.exists():
            return path
        for place, part in enumerate(parts[2:4], start=2):
            if folder := self.folders.get(part.casefold()):
                return folder.joinpath(*parts[place + 1 :])
        return path

    def named(self, name: str, limit: int = 5) -> list[Path]:
        """Files and folders with this name in the user's usual folders, down to the second level.

        People say "my notes file", not where it is. A model then asks for `notes.txt` and finds nothing.
        """
        wanted, found = Path(name).name.casefold(), []
        if not wanted or wanted in {".", ".."}:
            return []
        for folder in (*(self.folders[name] for name in ("desktop", "documents", "downloads")), self.home):
            for pattern in ("*", "*/*"):
                if folder == self.home and pattern != "*":
                    continue
                try:
                    entries = sorted(folder.glob(pattern))
                except OSError:
                    continue
                for entry in entries:
                    if entry.name.casefold() != wanted and entry.stem.casefold() != wanted:
                        continue
                    try:
                        self.never(entry)
                    except Forbidden:
                        continue
                    if entry not in found:
                        found.append(entry)
                    if len(found) >= limit:
                        return found
        return found

    def never(self, path: Path) -> None:
        """Raise for a place that no access level opens."""
        parts = [part.casefold() for part in path.parts]
        at_home = self.home in path.parents
        inside = [part.casefold() for part in path.relative_to(self.home).parts] if at_home else [""]
        of_programs = inside[0] in _PRIVATE and inside[:2] != _ICLOUD
        if any(part in _KEYS for part in parts) or is_secret(path) or of_programs:
            raise Forbidden("This place can hold keys or private data.")
        if self._data and (path == self._data or self._data in path.parents):
            raise Forbidden("NEXUS does not edit its own records.")

    def own(self, path: Path) -> bool:
        """Whether a path lies in the user's own folder, in one they added, or where they keep their projects."""
        return any(path == root or root in path.parents for root in (self.home, *self.roots, *self._of_projects()))

    def _of_projects(self) -> list[Path]:
        """`C:\\dev`, when `C:\\dev\\shop` is a project: whoever keeps one there puts the next one beside it."""
        beside = {path.parent for path in self._projects}
        shared = {self.home.parent, *_system_folders()}
        return [folder for folder in beside if folder != folder.parent and folder not in shared]

    def ground(self, path: Path) -> Path:
        """The project that a file or a folder is a part of, or else the folder it lies in."""
        folder = path if path.is_dir() else path.parent
        ends = {self.home, *self.folders.values()}
        for place in (folder, *folder.parents):
            if place in ends or place == place.parent:
                break
            if place in self._projects or any((place / name).exists() for name in (".git", *MANIFESTS)):
                return place
        return folder

    def check(self, path: Path) -> None:
        root = next((root for root in self.roots if path == root or root in path.parents), None)
        if root is None and path != self.home:
            raise Forbidden("This folder is outside the places you gave NEXUS.")
        inside = path.relative_to(root or self.home).parts
        if any(part.casefold() in _PRIVATE for part in inside) or is_secret(path):
            raise Forbidden("This place can hold keys or private data.")
        if self._data and (path == self._data or self._data in path.parents):
            raise Forbidden("NEXUS does not edit its own records.")
