"""Windows: the Start menu is the list of applications, `sc` manages services."""

import asyncio
import ctypes
import os
import re
import sys
from pathlib import Path
from typing import ClassVar

from nexus.infrastructure.hosts.base import Application, Host, HostError

_NOISE = re.compile(r"(?i)uninstall|désinstall|readme|release notes|documentation|website|\bhelp\b|\baide\b")


class WindowsHost(Host):
    name = "windows"
    files_label = "File Explorer"

    async def open_path(self, path: Path) -> None:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        try:
            await asyncio.to_thread(os.startfile, str(path))
        except OSError as error:
            raise HostError(f"Windows could not open {path.name}: {error.strerror}.") from error

    def applications(self) -> list[Application]:
        folders = [
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        ]
        found: dict[str, Application] = {}
        for folder in folders:
            for link in folder.rglob("*.lnk") if folder.is_dir() else ():
                if not _NOISE.search(link.stem):
                    found.setdefault(
                        link.stem.casefold(),
                        Application(link.stem.casefold(), link.stem, str(link)),
                    )
        return sorted(found.values(), key=lambda app: app.name.casefold())

    async def launch(self, application: Application) -> None:
        await self.open_path(Path(application.path))

    # The step of a volume key is 2%, so fifty presses down reach zero for certain.
    _KEYS: ClassVar[dict[str, int]] = {
        "up": 0xAF,
        "down": 0xAE,
        "mute": 0xAD,
        "pause": 0xB3,
        "next": 0xB0,
        "previous": 0xB1,
    }

    def _tap(self, code: int, times: int = 1) -> None:
        for _ in range(times):
            ctypes.windll.user32.keybd_event(code, 0, 0, 0)  # type: ignore[attr-defined]
            ctypes.windll.user32.keybd_event(code, 0, 2, 0)  # type: ignore[attr-defined]

    async def set_volume(self, action: str, amount: float) -> int | None:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        if action == "mute":
            await asyncio.to_thread(self._tap, self._KEYS["mute"])
            return None
        if action == "unmute":
            # Mute toggles, so nudge down then up: audible again, almost where it was.
            await asyncio.to_thread(lambda: (self._tap(self._KEYS["down"]), self._tap(self._KEYS["up"])))
            return None
        if action == "set":
            target = max(0, min(100, round(amount)))
            await asyncio.to_thread(
                lambda: (self._tap(self._KEYS["down"], 50), self._tap(self._KEYS["up"], round(target / 2)))
            )
            return target
        await asyncio.to_thread(
            self._tap, self._KEYS["up"] if amount >= 0 else self._KEYS["down"], max(1, round(abs(amount) / 2))
        )
        return None

    async def media_key(self, action: str) -> None:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        await asyncio.to_thread(self._tap, self._KEYS[("pause" if action == "resume" else action)])

    async def _service(self, service: str) -> str:
        """The installed name, such as `postgresql-x64-17`."""
        pattern = {
            "postgresql": r"postgresql[\w.-]*",
            "mysql": r"(?:mysql|mariadb)[\w.-]*",
            "redis": r"redis[\w.-]*",
            "mongodb": r"mongodb[\w.-]*",
            "docker": r"com\.docker\.service",
        }.get(service)
        if pattern is None:
            raise HostError(f"{service} is not a Windows service.")
        _, listing = await self.call(["sc.exe", "query", "type=", "service", "state=", "all"])
        match = re.search(rf"(?im)^SERVICE_NAME:\s*({pattern})\s*$", listing)
        if not match:
            raise HostError(f"No {service} service is installed on this computer.")
        return match.group(1)

    async def _control(self, verb: str, service: str) -> str:
        name = await self._service(service)
        code, output = await self.call(["sc.exe", verb, name])
        # 1056: already running. 1062: already stopped.
        if code in {0, 1056, 1062}:
            return name
        if code == 5:
            raise HostError(f"Windows only lets an administrator {verb} {name}. Do it from the Services app.")
        raise HostError(f"Windows could not {verb} {name}: {output.splitlines()[-1] if output else code}.")

    async def start_service(self, service: str) -> str:
        if service == "docker":
            app = next((a for a in self.applications() if a.id == "docker desktop"), None)
            if app:
                await self.launch(app)
                return app.name
        return await self._control("start", service)

    async def stop_service(self, service: str) -> str:
        return await self._control("stop", service)
