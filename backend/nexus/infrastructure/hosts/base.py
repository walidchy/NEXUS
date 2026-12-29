"""What NEXUS needs from an operating system. Each program starts from an argument list."""

import asyncio
import shutil
import subprocess
import sys
import webbrowser
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, NamedTuple

from nexus.domain.language.known import OF_A_PROGRAM


class HostError(Exception):
    """The system refused or could not do something. The message is written for the user."""


class Turned(NamedTuple):
    """A switch of the computer after it was turned."""

    said: str
    # Whether a second look saw it. None where Windows does not tell.
    seen: bool | None = None
    # The action, and its value, that bring back what was there before.
    before: tuple[str, str] | None = None
    # How bright the screen is now.
    level: int | None = None


@dataclass(frozen=True, slots=True)
class Application:
    id: str
    name: str
    path: str
    # What tells which program it is when the system shows its name in another language:
    # the file it runs, such as `notepad.exe`, and the package of a Store application.
    file: str = ""
    package: str = ""


# Editors that open a folder as a project, in order of preference.
EDITORS: tuple[tuple[str, str], ...] = (
    ("code", "VS Code"),
    ("cursor", "Cursor"),
    ("windsurf", "Windsurf"),
    ("codium", "VSCodium"),
    ("zed", "Zed"),
    ("subl", "Sublime Text"),
    ("idea", "IntelliJ IDEA"),
    ("phpstorm", "PhpStorm"),
    ("pycharm", "PyCharm"),
    ("webstorm", "WebStorm"),
)


class Host(ABC):
    name: str

    # Service names to try, most specific first. The system's own manager starts them.
    services: ClassVar[dict[str, tuple[str, ...]]] = {}

    def editor(self, chosen: str = "auto") -> tuple[str, str] | None:
        """The editor's executable and the name to show."""
        for command, label in EDITORS:
            if chosen in {"auto", command, label} and (found := self.command(command)):
                return found, label
        if chosen != "auto" and (found := shutil.which(chosen)):
            return found, Path(chosen).stem
        return None

    def command(self, name: str) -> str | None:
        """What starts the program that developers start by this word."""
        return shutil.which(name)

    async def open_in_editor(self, folder: Path, chosen: str = "auto") -> str:
        editor = await asyncio.to_thread(self.editor, chosen)
        if editor is None:
            await self.open_path(folder)
            return self.files_label
        await self.spawn([editor[0], str(folder)])
        return editor[1]

    files_label = "Files"

    async def spawn(self, argv: list[str], cwd: Path | None = None) -> int:
        """Start a program that outlives NEXUS. It shares no console and no pipes with it."""
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            process = await asyncio.to_thread(
                subprocess.Popen,
                argv,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=sys.platform != "win32",
                creationflags=flags,
            )
        except OSError as error:
            raise HostError(f"{Path(argv[0]).name} did not start: {error.strerror or error}.") from error
        return process.pid

    async def call(self, argv: list[str], limit: float = 30) -> tuple[int, str]:
        """Run a short command to its end and return its exit code and output."""
        try:
            process = await asyncio.create_subprocess_exec(
                *argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
        except OSError as error:
            raise HostError(f"{Path(argv[0]).name} is not available on this computer.") from error
        try:
            async with asyncio.timeout(limit):
                output, _ = await process.communicate()
        except TimeoutError as error:
            process.kill()
            await process.wait()
            raise HostError(f"{Path(argv[0]).name} did not answer in {limit:.0f} seconds.") from error
        return process.returncode or 0, output.decode(errors="replace").strip()

    async def open_address(self, address: str, browser: Application | None = None) -> None:
        """A page, in the browser the user has chosen for everything, or in this one."""
        if not address.startswith(("http://", "https://", *OF_A_PROGRAM)):
            raise HostError("Only web addresses can be opened in the browser.")
        if browser is not None:
            await self.start_with(browser, address)
        elif not await asyncio.to_thread(webbrowser.open, address):
            raise HostError("No browser is available on this computer.")

    async def open_mail(self, address: str) -> None:
        """A `mailto:` address, in the program that writes the user's e-mails. Nothing is sent."""
        if not address.startswith("mailto:"):
            raise HostError("This is not an e-mail.")
        if not await asyncio.to_thread(webbrowser.open, address):
            raise HostError("No mail program is set up on this computer.")

    async def control(self, action: str, value: str = "") -> Turned:
        """Change something of the computer itself."""
        raise HostError("NEXUS can only do this on Windows.")

    async def set_volume(self, action: str, amount: float) -> int | None:
        """Raise, lower, set or mute the loudness. Returns the level after, when it is known."""
        raise HostError("Changing the volume is not supported on this computer.")

    async def media_key(self, action: str) -> None:
        """Send play/pause, next or previous to whatever is playing."""
        raise HostError("Media keys are not supported on this computer.")

    @abstractmethod
    async def open_path(self, path: Path) -> None: ...

    @abstractmethod
    def applications(self) -> list[Application]: ...

    @abstractmethod
    async def launch(self, application: Application) -> None: ...

    @abstractmethod
    async def start_with(self, application: Application, what: str) -> None:
        """Start a program and give it one thing to open: a page, a folder or a file."""

    @abstractmethod
    async def start_service(self, service: str) -> str:
        """Ask the system's service manager. Returns the name that was started."""

    @abstractmethod
    async def stop_service(self, service: str) -> str: ...


def current_host() -> Host:
    if sys.platform == "win32":
        from nexus.infrastructure.hosts.windows import WindowsHost

        return WindowsHost()
    if sys.platform == "darwin":
        from nexus.infrastructure.hosts.macos import MacHost

        return MacHost()
    from nexus.infrastructure.hosts.linux import LinuxHost

    return LinuxHost()
