"""A newer NEXUS, found only when the user asks, and installed only after the user says so.

    check ─ download ─ compare the SHA-256 ─ the user confirms ─ the window compares it again and starts it

Nothing here runs by itself. NEXUS goes online for an update when the button is pressed, and never otherwise.
The installer replaces the program only. Settings, memory, automations, custom commands and downloaded models
live in a folder of their own and are not touched.
"""

import asyncio
import hashlib
import logging
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from nexus import __version__
from nexus.application.bus import Bus
from nexus.infrastructure.shell import Shell

log = logging.getLogger(__name__)

REPOSITORY = "walidchy/NEXUS"
INSTALLER = "NEXUS.dmg" if sys.platform == "darwin" else "NEXUS-Setup.exe"
_LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
# Where a release may send a download. Anything else is refused before a byte is read.
_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
_LARGEST = 600 * 1024 * 1024
_DIGEST = re.compile(r"\b[0-9a-fA-F]{64}\b")
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


class UpdateError(Exception):
    """Something the user can read, and do something about."""


class Update(BaseModel):
    """Where an update stands."""

    current: str = __version__
    state: Literal["unknown", "current", "available", "downloading", "ready", "failed"] = "unknown"
    latest: str = ""
    notes: str = ""
    published_at: str = ""
    page: str = ""
    bytes: int = 0
    done: int = 0
    sha256: str = ""
    problem: str = ""
    checked_at: str = ""


def newer(latest: str, current: str) -> bool:
    """Whether `latest` comes after `current`. A version that cannot be read is never newer."""
    found, mine = _VERSION.match(latest.strip()), _VERSION.match(current.strip())
    if not found or not mine:
        return False
    return tuple(map(int, found.groups())) > tuple(map(int, mine.groups()))


def _trusted(url: str) -> bool:
    address = httpx.URL(url)
    return address.scheme == "https" and address.host in _HOSTS


class Updates:
    def __init__(
        self,
        folder: Path,
        bus: Bus,
        shell: Shell,
        client: Callable[[], httpx.AsyncClient] | None = None,
        current: str = __version__,
    ) -> None:
        self._folder, self._bus, self._shell, self._current = folder, bus, shell, current
        self._client = client or (lambda: httpx.AsyncClient(timeout=30, follow_redirects=False))
        self.view = Update(current=current)
        self._assets: dict[str, str] = {}
        self._installer: Path | None = None
        self._busy = asyncio.Lock()

    def _change(self, **changes: Any) -> Update:
        self.view = self.view.model_copy(update=changes)
        self._bus.publish("update.changed", self.view)
        return self.view

    async def _get(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        """Follow redirects by hand, so every hop is one of the hosts a release may use."""
        for _ in range(5):
            if not _trusted(url):
                raise UpdateError("The update points somewhere unexpected, so it was not read.")
            answer = await client.get(url, headers={"accept": "application/vnd.github+json", "user-agent": "NEXUS"})
            if answer.is_redirect and (onward := answer.headers.get("location")):
                url = str(answer.url.join(onward))
                continue
            answer.raise_for_status()
            return answer
        raise UpdateError("The update was sent in circles.")

    async def check(self) -> Update:
        """Ask GitHub for the latest release. The only thing sent is the request itself."""
        async with self._busy:
            try:
                async with self._client() as client:
                    release = (await self._get(client, _LATEST)).json()
            except UpdateError as error:
                return self._change(state="failed", problem=str(error))
            except (httpx.HTTPError, ValueError) as error:
                log.warning("Looking for an update failed: %s", error)
                return self._change(
                    state="failed", problem="GitHub could not be reached. Check the connection and try again."
                )
            latest = str(release.get("tag_name", "")).removeprefix("v")
            assets = {str(asset.get("name")): asset for asset in release.get("assets", []) if isinstance(asset, dict)}
            now = datetime.now(UTC).isoformat(timespec="seconds")
            if not newer(latest, self._current):
                self._assets, self._installer = {}, None
                return self._change(
                    state="current", latest=latest, notes="", problem="", checked_at=now, bytes=0, done=0, sha256=""
                )
            if INSTALLER not in assets or f"{INSTALLER}.sha256" not in assets:
                return self._change(
                    state="failed",
                    latest=latest,
                    checked_at=now,
                    problem="This release has no installer with a SHA-256 beside it.",
                )
            self._assets = {name: str(asset.get("browser_download_url", "")) for name, asset in assets.items()}
            self._installer = None
            return self._change(
                state="available",
                latest=latest,
                notes=str(release.get("body") or "").strip()[:20000],
                published_at=str(release.get("published_at") or ""),
                page=str(release.get("html_url") or ""),
                bytes=int(assets[INSTALLER].get("size") or 0),
                done=0,
                sha256="",
                problem="",
                checked_at=now,
            )

    async def download(self) -> Update:
        """Fetch the installer and the digest published beside it, and keep the file only if they agree."""
        if self.view.state not in {"available", "failed"} or not self._assets:
            raise UpdateError("Look for an update first.")
        async with self._busy:
            name = Path(INSTALLER)
            target = self._folder / f"{name.stem}-{self.view.latest}{name.suffix}"
            self._folder.mkdir(parents=True, exist_ok=True)
            self._change(state="downloading", done=0, problem="")
            try:
                async with self._client() as client:
                    published = (await self._get(client, self._assets[f"{INSTALLER}.sha256"])).text
                    wanted = _DIGEST.search(published)
                    if not wanted:
                        raise UpdateError("The published SHA-256 could not be read.")
                    found = await self._fetch(client, self._assets[INSTALLER], target)
            except UpdateError as error:
                target.unlink(missing_ok=True)
                return self._change(state="failed", problem=str(error))
            except (httpx.HTTPError, OSError) as error:
                target.unlink(missing_ok=True)
                log.warning("Downloading the update failed: %s", error)
                return self._change(state="failed", problem="The download did not finish. Try again.")
            if found != wanted.group(0).lower():
                target.unlink(missing_ok=True)
                log.error("The update did not match its published SHA-256")
                return self._change(
                    state="failed", problem="The file does not match its published SHA-256, so it was deleted."
                )
            self._installer = target
            return self._change(state="ready", sha256=found, done=target.stat().st_size)

    async def _fetch(self, client: httpx.AsyncClient, url: str, target: Path) -> str:
        url = await self._resolve(client, url)
        digest, done, told = hashlib.sha256(), 0, 0
        async with client.stream("GET", url, headers={"user-agent": "NEXUS"}) as answer:
            answer.raise_for_status()
            with target.open("wb") as file:
                async for piece in answer.aiter_bytes(1 << 16):
                    done += len(piece)
                    if done > _LARGEST:
                        raise UpdateError("The update is larger than an installer can be.")
                    digest.update(piece)
                    file.write(piece)
                    if done - told > 2_000_000:
                        told = done
                        self._change(done=done)
        return digest.hexdigest()

    async def _resolve(self, client: httpx.AsyncClient, url: str) -> str:
        """The last address of a download, with every hop checked."""
        for _ in range(5):
            if not _trusted(url):
                raise UpdateError("The update points somewhere unexpected, so it was not read.")
            answer = await client.head(url, headers={"user-agent": "NEXUS"})
            if answer.is_redirect and (onward := answer.headers.get("location")):
                url = str(answer.url.join(onward))
                continue
            return url
        raise UpdateError("The update was sent in circles.")

    def install(self, version: str) -> None:
        """The user has confirmed this version. Hand the file to the window, which compares it once more and starts it."""
        if self.view.state != "ready" or self._installer is None or not self._installer.is_file():
            raise UpdateError("Download the update first.")
        if version != self.view.latest:
            raise UpdateError("That is not the version that was downloaded.")
        if not self._shell.attached:
            raise UpdateError("Updates are installed from the desktop application.")
        log.info("Installing NEXUS %s after the user confirmed it", version)
        self._shell.install(str(self._installer), self.view.sha256)
