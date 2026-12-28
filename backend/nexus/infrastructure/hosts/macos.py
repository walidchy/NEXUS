"""macOS: `open` starts applications, Homebrew manages services."""

import shutil
from pathlib import Path
from typing import ClassVar

from nexus.infrastructure.hosts.base import Application, Host, HostError


class MacHost(Host):
    name = "macos"
    files_label = "Finder"
    services: ClassVar[dict[str, tuple[str, ...]]] = {
        "postgresql": ("postgresql@17", "postgresql@16", "postgresql@15", "postgresql"),
        "mysql": ("mysql", "mariadb"),
        "redis": ("redis",),
        "mongodb": ("mongodb-community",),
        "ollama": ("ollama",),
    }

    async def open_path(self, path: Path) -> None:
        await self.spawn(["/usr/bin/open", str(path)])

    def applications(self) -> list[Application]:
        folders = (
            Path("/Applications"),
            Path("/System/Applications"),
            Path.home() / "Applications",
        )
        return [
            Application(app.stem.casefold(), app.stem, str(app))
            for folder in folders
            for app in sorted(folder.glob("*.app"))
        ]

    async def launch(self, application: Application) -> None:
        await self.spawn(["/usr/bin/open", "-a", application.path])

    async def start_with(self, application: Application, what: str) -> None:
        await self.spawn(["/usr/bin/open", "-a", application.path, what])

    async def _control(self, verb: str, service: str) -> str:
        brew = shutil.which("brew")
        if brew is None:
            raise HostError("Homebrew is needed to manage services on macOS.")
        _, listing = await self.call([brew, "services", "list"])
        installed = {line.split()[0] for line in listing.splitlines()[1:] if line.split()}
        name = next((name for name in self.services.get(service, ()) if name in installed), None)
        if name is None:
            raise HostError(f"No {service} service is installed on this computer.")
        code, output = await self.call([brew, "services", verb, name])
        if code != 0:
            raise HostError(f"Homebrew could not {verb} {name}: {output.splitlines()[-1] if output else code}")
        return name

    async def start_service(self, service: str) -> str:
        return await self._control("start", service)

    async def stop_service(self, service: str) -> str:
        return await self._control("stop", service)
