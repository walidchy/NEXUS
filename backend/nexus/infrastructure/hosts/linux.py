"""Linux: desktop entries list the applications, systemd manages services."""

import asyncio
import configparser
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import ClassVar

from nexus.infrastructure.hosts.base import Application, Host, HostError

_OPENER_ANSWERS_WITHIN = 2.0


class LinuxHost(Host):
    name = "linux"
    services: ClassVar[dict[str, tuple[str, ...]]] = {
        "postgresql": ("postgresql",),
        "mysql": ("mysql", "mariadb"),
        "redis": ("redis-server", "redis"),
        "mongodb": ("mongod", "mongodb"),
        "docker": ("docker",),
        "ollama": ("ollama",),
    }

    async def open_path(self, path: Path) -> None:
        opener = shutil.which("xdg-open")
        if opener is None:
            raise HostError("No file manager is available on this computer.")
        try:
            process = await asyncio.create_subprocess_exec(
                opener,
                str(path),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as error:
            raise HostError(f"xdg-open did not start: {error.strerror or error}.") from error
        # It says no with its exit code, and quickly. A file manager that stays in front of it says nothing.
        try:
            async with asyncio.timeout(_OPENER_ANSWERS_WITHIN):
                refused = await process.wait()
        except TimeoutError:
            return
        if refused:
            raise HostError("No file manager is available on this computer.")

    def applications(self) -> list[Application]:
        data = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
        folders = [
            Path.home() / ".local/share/applications",
            *(Path(folder) / "applications" for folder in data),
        ]
        found: dict[str, Application] = {}
        for folder in folders:
            for entry in sorted(folder.glob("*.desktop")) if folder.is_dir() else ():
                app = _read_entry(entry)
                if app:
                    found.setdefault(app.id, app)
        return sorted(found.values(), key=lambda app: app.name.casefold())

    async def launch(self, application: Application) -> None:
        await self.spawn(_command(application))

    async def start_with(self, application: Application, what: str) -> None:
        await self.spawn([*_command(application), what])

    async def set_volume(self, action: str, amount: float) -> int | None:
        if shutil.which("wpctl"):
            node = "@DEFAULT_AUDIO_SINK@"
            if action in {"mute", "unmute"}:
                await self.call(["wpctl", "set-mute", node, "1" if action == "mute" else "0"])
                return None
            if action == "set":
                target = max(0, min(100, round(amount)))
                await self.call(["wpctl", "set-volume", node, f"{target / 100:.2f}"])
                return target
            await self.call(["wpctl", "set-volume", node, f"{abs(amount) / 100:.2f}{'+' if amount >= 0 else '-'}"])
            return None
        raise HostError("No volume control is available on this computer.")

    async def media_key(self, action: str) -> None:
        if shutil.which("playerctl"):
            verb = {"pause": "play-pause", "resume": "play-pause", "next": "next", "previous": "previous"}[action]
            await self.call(["playerctl", verb])
            return
        raise HostError("No media control is available on this computer.")

    async def _control(self, verb: str, service: str) -> str:
        manager = shutil.which("systemctl")
        problem = f"{service} is not managed by systemd here."
        if manager and Path("/run/systemd/system").is_dir():
            for unit in self.services.get(service, ()):
                code, output = await self.call([manager, "--no-ask-password", verb, unit])
                if code == 0:
                    return unit
                if "not found" not in output.lower() and "not loaded" not in output.lower():
                    problem = f"The system refused to {verb} {unit}: {output.splitlines()[-1] if output else code}"
        raise HostError(problem)

    async def start_service(self, service: str) -> str:
        return await self._control("start", service)

    async def stop_service(self, service: str) -> str:
        return await self._control("stop", service)


def _command(application: Application) -> list[str]:
    # `%U` and its relatives stand for what is to be opened, which comes last.
    argv = [part for part in shlex.split(application.path) if not part.startswith("%")]
    if not argv:
        raise HostError(f"{application.name} has no command to start.")
    return argv


def _read_entry(path: Path) -> Application | None:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
        entry = parser["Desktop Entry"]
    except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
        return None
    if entry.get("Type") != "Application" or entry.get("NoDisplay") == "true" or "Exec" not in entry:
        return None
    name = entry.get("Name", path.stem)
    return Application(name.casefold(), name, entry["Exec"])
