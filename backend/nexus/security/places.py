"""Which files NEXUS may touch. Every path from a sentence passes through here."""

import os
import re
from pathlib import Path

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


class Forbidden(Exception):
    """A place NEXUS never touches, whoever asks."""


def is_secret(path: Path) -> bool:
    return bool(_SECRET_NAME.match(path.name))


class Places:
    """The user's own folders, plus the ones added in settings."""

    def __init__(self, roots: list[Path], home: Path | None = None, data: Path | None = None) -> None:
        self.home = (home or Path.home()).resolve()
        self._data = data.resolve() if data else None
        personal = [self.home / name for name in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")]
        self.roots = [path.resolve() for path in (*personal, *roots)]

    def known(self, name: str) -> Path | None:
        """`downloads`, `documents`… as used in a sentence."""
        return {
            "downloads": self.home / "Downloads",
            "documents": self.home / "Documents",
            "desktop": self.home / "Desktop",
            "pictures": self.home / "Pictures",
            "home": self.home,
        }.get(name)

    def resolve(self, said: str) -> Path:
        """Turn what was said into a real path, following links, then check that it is allowed."""
        text = said.strip().strip("\"'")
        if "\0" in text or text.startswith(("\\\\", "//")):
            raise Forbidden("Network and device paths are not supported.")
        named = self.known(text.casefold())
        path = named or Path(text).expanduser()
        if not path.is_absolute():
            path = self.home / path
        # `name.txt:stream` hides data beside a file on Windows, and `CON` is a device.
        if any(":" in part for part in path.parts[1:]) or any(_DEVICE.match(part) for part in path.parts):
            raise Forbidden("This name is reserved by the system.")
        # realpath follows every link, so a link inside Documents cannot lead outside of it.
        real = Path(os.path.realpath(path))
        self.check(real)
        return real

    def check(self, path: Path) -> None:
        root = next((root for root in self.roots if path == root or root in path.parents), None)
        if root is None and path != self.home:
            raise Forbidden("This folder is outside the places you gave NEXUS.")
        inside = path.relative_to(root or self.home).parts
        if any(part.casefold() in _PRIVATE for part in inside) or is_secret(path):
            raise Forbidden("This place can hold keys or private data.")
        if self._data and (path == self._data or self._data in path.parents):
            raise Forbidden("NEXUS does not edit its own records.")
