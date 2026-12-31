"""Windows: the Start menu is the list of applications, `sc` manages services."""

import asyncio
import contextlib
import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import ClassVar

from nexus.domain.language.known import PROGRAMS, program_of
from nexus.infrastructure.hosts.base import Application, Host, HostError, Turned

log = logging.getLogger(__name__)

_NOISE = re.compile(r"(?i)uninstall|désinstall|readme|release notes|documentation|website|\bhelp\b|\baide\b")
# Seconds before the folders for programs are gone through again for one that was not there.
_LOOKS_AGAIN = 60.0
# Asks Windows for its own list of the Start menu. Nothing of the user goes into this line.
_START_APPS = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"


def _may_come_in_front() -> None:
    """Let what is opened now come in front of what the user works in.

    Windows gives that choice only to the program from which the last input came, and to one that has just been started. A
    folder is shown by a program that runs already: it came up behind everything, and nothing was to be seen of it. The
    mouse that moves by nothing is input, and whoever may choose the window in front may let any other program do it."""
    if sys.platform == "win32":
        ctypes.windll.user32.mouse_event(0x0001, 0, 0, 0, 0)
        ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)


async def _start(what: str) -> None:
    """Open this as a double click does."""
    if sys.platform == "win32":
        _may_come_in_front()
        await asyncio.to_thread(os.startfile, what)


class WindowsHost(Host):
    name = "windows"
    files_label = "File Explorer"

    def __init__(self) -> None:
        # Program files that were found once, and every one that lay in the folders for programs at the last look.
        self._found: dict[str, str] = {}
        self._installed: dict[str, str] = {}
        self._looked = float("-inf")

    async def spawn(self, argv: list[str], cwd: Path | None = None) -> int:
        _may_come_in_front()
        return await super().spawn(argv, cwd)

    async def open_address(self, address: str, browser: Application | None = None) -> None:
        _may_come_in_front()
        await super().open_address(address, browser)

    async def open_path(self, path: Path) -> None:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        try:
            await _start(str(path))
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
        # Calculator, Paint, WhatsApp: applications from the Store have no shortcut file. Windows lists them.
        for name, start in self._start_menu():
            if _NOISE.search(name):
                continue
            file = start.rsplit("\\", 1)[-1].casefold() if start.casefold().endswith(".exe") else ""
            package = start.split("!", 1)[0] if "!" in start and "\\" not in start else ""
            shortcut = found.get(name.casefold())
            where = shortcut.path if shortcut else f"shell:AppsFolder\\{start}"
            found[name.casefold()] = Application(name.casefold(), name, where, file, package)
        # Parts of Windows itself are in no list, and are always there: Settings, Task Manager.
        here = {known.id for app in found.values() if (known := program_of(app.file, app.package, app.name))}
        for program in PROGRAMS:
            if program.start and program.id not in here:
                found.setdefault(
                    program.name.casefold(),
                    Application(program.name.casefold(), program.name, program.start, next(iter(program.files), "")),
                )
        return sorted(found.values(), key=lambda app: app.name.casefold())

    @staticmethod
    def _start_menu() -> list[tuple[str, str]]:
        """Every entry of the Start menu as Windows lists it: its name, and the name Windows starts it by."""
        if sys.platform != "win32":
            return []
        try:
            done = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _START_APPS],
                capture_output=True,
                timeout=30,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            listed = json.loads(done.stdout.decode("utf-8", "replace").strip() or "[]")
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            log.warning("Windows did not give its list of the Start menu: %s", error)
            return []
        entries = [listed] if isinstance(listed, dict) else listed if isinstance(listed, list) else []
        return [
            (str(entry["Name"]), str(entry["AppID"]))
            for entry in entries
            if isinstance(entry, dict) and entry.get("Name") and entry.get("AppID")
        ]

    async def launch(self, application: Application) -> None:
        where = application.path
        if where.casefold().startswith("shell:"):
            # An application from the Store has no file to open. Explorer starts it by its name in the Start menu.
            await self.spawn(["explorer.exe", where])
        elif "\\" not in where and "/" not in where:
            # A part of Windows itself, by the name Windows knows: `calc.exe`, `ms-settings:`.
            if sys.platform != "win32":
                raise HostError("This only works on Windows.")
            try:
                await _start(where)
            except OSError as error:
                raise HostError(f"Windows could not open {application.name}: {error.strerror}.") from error
        else:
            await self.open_path(Path(where))

    async def start_with(self, application: Application, what: str) -> None:
        """A shortcut of the Start menu takes nothing to open along, so the program behind it is started."""
        known = program_of(application.file, application.package, application.name)
        files = known.files if known else tuple(filter(None, [application.file]))
        program = await asyncio.to_thread(self._program, files) or behind(Path(application.path))
        if program is None:
            raise HostError(f"The program file of {application.name} was not found.")
        await self.spawn([program, what])

    def command(self, name: str) -> str | None:
        """An editor is found where it is installed. Its command is in the path only if that was ticked when it was
        installed, and a program that starts with Windows may see an older path. Behind `code` is a script, too, that
        opens a black window for a moment."""
        files = next((program.files for program in PROGRAMS if program.id == name), ())
        return self._program(files) or shutil.which(name)

    def _program(self, files: tuple[str, ...]) -> str | None:
        """Where one of these program files lies: as Windows was told, or in the usual folders for programs."""
        for file in files:
            if (known := self._found.get(file)) and Path(known).is_file():
                return known
            if found := _told_to_windows(file) or self._among_the_programs(file):
                self._found[file] = found
                return found
        return None

    def _among_the_programs(self, file: str) -> str | None:
        """Going through these folders takes seconds, so one look answers for every program for a minute."""
        if (at := self._installed.get(file.casefold())) and Path(at).is_file():
            return at
        if time.monotonic() - self._looked < _LOOKS_AGAIN:
            return None
        self._installed, self._looked = _installed(), time.monotonic()
        return self._installed.get(file.casefold())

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

    async def open_mail(self, address: str) -> None:
        if sys.platform != "win32" or not address.startswith("mailto:"):
            raise HostError("This is not an e-mail.")
        try:
            await _start(address)
        except OSError as error:
            raise HostError("No mail program is set up on this computer.") from error

    async def control(self, action: str, value: str = "") -> Turned:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        return await asyncio.to_thread(self._change, action, value)

    @staticmethod
    def _change(action: str, value: str) -> Turned:
        if sys.platform != "win32":
            raise HostError("This only works on Windows.")
        from nexus.infrastructure.hosts import windows_control as windows

        match action:
            case "dark mode" | "light mode":
                light, kept = windows.set_shade(action == "light mode")
                return Turned(f"{action.capitalize()} is on", kept, ("light mode" if light else "dark mode", ""))
            case "wallpaper":
                before = windows.wallpaper()
                return Turned(f"{Path(value).name} is the wallpaper", windows.set_wallpaper(value), (action, before))
            case "brightness":
                was, wanted, level = windows.set_brightness(value)
                return Turned(f"The brightness is {level}%", abs(level - wanted) <= 5, (action, str(was)), level)
            case "wifi on" | "wifi off" | "bluetooth on" | "bluetooth off":
                kind, _, state = action.partition(" ")
                named = "Wi-Fi" if kind == "wifi" else "Bluetooth"
                on, kept = windows.set_radio("WiFi" if kind == "wifi" else named, state == "on")
                return Turned(f"{named} is {state}", kept, (f"{kind} {'on' if on else 'off'}", ""))
            case "lock":
                windows.lock()
                return Turned("The computer is locked")
            case "sleep":
                windows.sleep()
                return Turned("The computer goes to sleep")
            case "shut down" | "restart":
                windows.switch_off(int(value), action == "restart")
                when = f"in {round(int(value) / 60)} minutes" if int(value) >= 60 else f"in {value} seconds"
                word = "restarts" if action == "restart" else "shuts down"
                return Turned(f"The computer {word} {when}. “Cancel the shut down” stops it")
            case "cancel shut down":
                there = windows.stay_on()
                return Turned("The computer stays on" if there else "No shut down was waiting. The computer stays on")
            case "empty recycle bin":
                windows.empty_bin()
                return Turned("The recycle bin is empty")
        raise HostError(f"NEXUS cannot do this: {action}.")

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


def _told_to_windows(file: str) -> str | None:
    """Browsers and many others write down where they are, so that their name alone starts them."""
    if sys.platform != "win32":
        return None
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError):
            where = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{file}").strip('" ')
            if Path(where).is_file():
                return where
    return None


def _installed() -> dict[str, str]:
    """The program files in the folders for programs, such as `Microsoft VS Code/Code.exe`, at most three folders deep.

    Of two with one name counts the one of this user, and then the one that lies less deep.
    """
    own, shared = os.environ.get("LOCALAPPDATA"), ("ProgramFiles", "ProgramFiles(x86)")
    roots = [Path(own) / "Programs"] if own else []
    roots += [Path(folder) for name in shared if (folder := os.environ.get(name))]
    found: dict[str, str] = {}
    for root in roots:
        level = [str(root)]
        for depth in range(4):
            below = list[str]()
            for folder in level:
                with contextlib.suppress(OSError), os.scandir(folder) as entries:
                    for entry in sorted(entries, key=lambda one: one.name.casefold()):
                        if entry.is_dir(follow_symlinks=False):
                            below.append(entry.path)
                        elif depth and entry.name.casefold().endswith(".exe"):
                            found.setdefault(entry.name.casefold(), entry.path)
            level = below
    return found


def behind(shortcut: Path) -> str | None:
    """The program file a shortcut leads to. The place is written in it twice, and the second one can hold any letter."""
    try:
        data = shortcut.read_bytes() if shortcut.suffix.casefold() == ".lnk" else b""
        flags, at = int.from_bytes(data[20:24], "little"), 76
        if not flags & 2:  # it says nothing about where the file is
            return None
        if flags & 1:
            at += 2 + int.from_bytes(data[at : at + 2], "little")
        info = data[at : at + int.from_bytes(data[at : at + 4], "little")]
        head, where = int.from_bytes(info[4:8], "little"), int.from_bytes(info[16:20], "little")
        if head >= 0x24 and (wide := int.from_bytes(info[28:32], "little")):
            text = info[wide:].decode("utf-16-le", "replace").split("\0", 1)[0]
        else:
            text = info[where:].split(b"\0", 1)[0].decode("mbcs" if sys.platform == "win32" else "cp1252", "replace")
    except (OSError, ValueError, LookupError):
        return None
    return text if text and Path(text).is_file() else None
