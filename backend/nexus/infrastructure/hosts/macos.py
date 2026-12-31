"""macOS: the folders for programs are the list of applications, `open` starts them, Homebrew manages services."""

import asyncio
import contextlib
import logging
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
from itertools import chain
from pathlib import Path
from typing import Any, ClassVar

from nexus.domain.language.known import called
from nexus.infrastructure.hosts.base import Application, Host, HostError, Turned

log = logging.getLogger(__name__)

_NOISE = re.compile(r"(?i)uninstall|désinstall|release notes|crash report|\bhelper\b|\bupdater\b")
# Where programs lie. Safari is kept with the system, and the Finder is no program that anybody installs.
_FOLDERS = (Path("/Applications"), Path("/System/Applications"), Path("/System/Cryptexes/App/System/Applications"))
_FINDER = Path("/System/Library/CoreServices/Finder.app")
# The command that comes inside an editor, and opens a folder in the window that is there.
_INSIDE = {
    "code": "Visual Studio Code.app/Contents/Resources/app/bin/code",
    "cursor": "Cursor.app/Contents/Resources/app/bin/cursor",
    "windsurf": "Windsurf.app/Contents/Resources/app/bin/windsurf",
    "codium": "VSCodium.app/Contents/Resources/app/bin/codium",
    "zed": "Zed.app/Contents/MacOS/cli",
    "subl": "Sublime Text.app/Contents/SharedSupport/bin/subl",
    "idea": "IntelliJ IDEA.app/Contents/MacOS/idea",
    "phpstorm": "PhpStorm.app/Contents/MacOS/phpstorm",
    "pycharm": "PyCharm.app/Contents/MacOS/pycharm",
    "webstorm": "WebStorm.app/Contents/MacOS/webstorm",
}
_OF_HOMEBREW = ("/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin")
_SAYS_ITS_PATH = 'printf "\\n%s%s\\n" "nexus-path=" "$PATH"'
_KEYS = {"pause": "play", "resume": "play", "next": "next", "previous": "previous"}


class MacHost(Host):
    name = "macos"
    files_label = "Finder"
    services: ClassVar[dict[str, tuple[str, ...]]] = {
        "postgresql": ("postgresql@18", "postgresql@17", "postgresql@16", "postgresql@15", "postgresql"),
        "mysql": ("mysql", "mariadb"),
        "redis": ("redis",),
        "mongodb": ("mongodb-community",),
        "ollama": ("ollama",),
    }

    def __init__(self) -> None:
        if sys.platform == "darwin":
            # Started from the Dock it has no language, and what the clipboard is given in Arabic comes out as signs.
            os.environ.setdefault("LANG", "en_US.UTF-8")
            _on_the_path(_OF_HOMEBREW)
            threading.Thread(target=_as_the_shell_has_it, name="the path of the shell", daemon=True).start()

    # -- opening ------------------------------------------------------------------------------

    async def _open(self, words: list[str], name: str) -> None:
        """What a double click does. The program comes in front."""
        code, said = await self.call(["/usr/bin/open", *words])
        if code:
            raise HostError(f"macOS could not open {name}: {_last(said) or code}")

    async def open_path(self, path: Path) -> None:
        await self._open([str(path)], path.name)

    async def open_address(self, address: str, browser: Application | None = None) -> None:
        if browser is None and address.startswith(("http://", "https://")):
            await self._open([address], "the browser")
        else:
            await super().open_address(address, browser)

    async def open_mail(self, address: str) -> None:
        if not address.startswith("mailto:"):
            raise HostError("This is not an e-mail.")
        await self._open([address], "a mail program")

    def applications(self) -> list[Application]:
        found: dict[str, Application] = {}
        for folder in (*_FOLDERS, Path.home() / "Applications"):
            # The programs of one maker often lie in a folder of their own.
            for app in sorted(chain(folder.glob("*.app"), folder.glob("*/*.app"))):
                if not _NOISE.search(app.stem):
                    found.setdefault(app.stem.casefold(), described(app))
        if _FINDER.is_dir():
            found.setdefault("finder", described(_FINDER))
        return sorted(found.values(), key=lambda app: app.name.casefold())

    async def launch(self, application: Application) -> None:
        await self._open(["-a", application.path], application.name)

    async def start_with(self, application: Application, what: str) -> None:
        await self._open(["-a", application.path, what], application.name)

    def command(self, name: str) -> str | None:
        inside = _INSIDE.get(name)
        places = (Path("/Applications"), Path.home() / "Applications") if inside else ()
        return next((str(place / inside) for place in places if inside and (place / inside).is_file()), None) or (
            shutil.which(name)
        )

    # -- the computer itself ------------------------------------------------------------------

    async def _told(self, *lines: str) -> str:
        """Run a few lines of AppleScript and return what the last one gave."""
        code, said = await self.call(["/usr/bin/osascript", *(part for line in lines for part in ("-e", line))])
        if code and "-1743" in said:
            raise HostError(
                "macOS does not let NEXUS do this yet. Allow it in System Settings, Privacy & Security, Automation."
            )
        if code:
            raise HostError(f"macOS refused: {_last(said) or code}")
        return said

    async def set_volume(self, action: str, amount: float) -> int | None:
        if action in {"mute", "unmute"}:
            await self._told(f"set volume output muted {'true' if action == 'mute' else 'false'}")
            return None
        before = await self._loudness() if action != "set" else 0
        wanted = max(0, min(100, round(before + amount)))
        await self._told(f"set volume output volume {wanted}")
        return await self._loudness()

    async def _loudness(self) -> int:
        said = await self._told("output volume of (get volume settings)")
        if not said.isdigit():
            raise HostError("This loudspeaker does not let the Mac change its volume. It has buttons of its own.")
        return int(said)

    async def media_key(self, action: str) -> None:
        if sys.platform != "darwin":
            raise HostError("This only works on a Mac.")
        from nexus.infrastructure.hosts import macos_control as mac

        await asyncio.to_thread(mac.media_key, _KEYS[action])

    async def control(self, action: str, value: str = "") -> Turned:
        """The switches of the computer. What can be read back is read back."""
        match action:
            case "dark mode" | "light mode":
                dark = 'tell application "System Events" to tell appearance preferences to '
                was = await self._told(dark + "get dark mode")
                await self._told(dark + f"set dark mode to {'true' if action == 'dark mode' else 'false'}")
                now = await self._told(dark + "get dark mode")
                before = "dark mode" if was == "true" else "light mode"
                return Turned(f"{action.capitalize()} is on", (now == "true") == (action == "dark mode"), (before, ""))
            case "sleep":
                await self._call_or_refuse(["/usr/bin/pmset", "sleepnow"])
                return Turned("The computer goes to sleep")
            case "empty recycle bin":
                await self._told('tell application "Finder" to empty trash')
                return Turned("The trash is empty")
            case "wifi on" | "wifi off":
                return await self._wifi(action.removeprefix("wifi "))
            case "shut down" | "restart":
                return self._leaves(action, int(value))
            case "cancel shut down":
                there = _stays()
                return Turned("The computer stays on" if there else "No shut down was waiting. The computer stays on")
        return await asyncio.to_thread(self._change, action, value)

    @staticmethod
    def _change(action: str, value: str) -> Turned:
        """What has no command of its own, and is asked of the libraries of the system."""
        if sys.platform != "darwin":
            raise HostError("This only works on a Mac.")
        from nexus.infrastructure.hosts import macos_control as mac

        match action:
            case "wallpaper":
                before = mac.wallpaper()
                return Turned(f"{Path(value).name} is the wallpaper", mac.set_wallpaper(value), (action, before))
            case "brightness":
                was, wanted, level = mac.set_brightness(value)
                return Turned(f"The brightness is {level}%", abs(level - wanted) <= 5, (action, str(was)), level)
            case "bluetooth on" | "bluetooth off":
                state = action.removeprefix("bluetooth ")
                on, kept = mac.set_bluetooth(state == "on")
                return Turned(f"Bluetooth is {state}", kept, (f"bluetooth {'on' if on else 'off'}", ""))
            case "lock":
                mac.lock()
                return Turned("The computer is locked")
        raise HostError(f"NEXUS cannot do this on a Mac: {action}.")

    async def _call_or_refuse(self, argv: list[str]) -> str:
        code, said = await self.call(argv)
        if code:
            raise HostError(f"macOS refused: {_last(said) or code}")
        return said

    async def _wifi(self, state: str) -> Turned:
        tool = "/usr/sbin/networksetup"
        found = re.search(r"Wi-Fi\s*\nDevice: (\S+)", await self._call_or_refuse([tool, "-listallhardwareports"]))
        if found is None:
            raise HostError("This computer has no Wi-Fi that macOS can switch.")
        ask = [tool, "-getairportpower", found[1]]
        was = (await self._call_or_refuse(ask)).casefold().endswith("on")
        await self._call_or_refuse([tool, "-setairportpower", found[1], state])
        now = (await self._call_or_refuse(ask)).casefold().endswith("on")
        return Turned(f"Wi-Fi is {state}", now == (state == "on"), (f"wifi {'on' if was else 'off'}", ""))

    @staticmethod
    def _leaves(action: str, seconds: int) -> Turned:
        """macOS has a shut down for later only for an administrator. So a small program waits, and then asks as the menu
        does. It outlives NEXUS, and `_stays` finds it by its name."""
        _stays()
        verb = "restart" if action == "restart" else "shut down"
        line = f"sleep {seconds}; exec /usr/bin/osascript -e 'tell application \"System Events\" to {verb}'"
        nothing = subprocess.DEVNULL
        subprocess.Popen(
            ["/bin/sh", "-c", line, _WAITS], stdin=nothing, stdout=nothing, stderr=nothing, start_new_session=True
        )
        when = f"in {round(seconds / 60)} minutes" if seconds >= 60 else f"in {seconds} seconds"
        word = "restarts" if action == "restart" else "shuts down"
        return Turned(f"The computer {word} {when}. “Cancel the shut down” stops it")

    # -- services -----------------------------------------------------------------------------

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
            raise HostError(f"Homebrew could not {verb} {name}: {_last(output) or code}")
        return name

    async def start_service(self, service: str) -> str:
        if service == "docker":
            app = next((app for app in self.applications() if app.id == "docker"), None)
            if app:
                await self.launch(app)
                return app.name
        return await self._control("start", service)

    async def stop_service(self, service: str) -> str:
        return await self._control("stop", service)


def described(app: Path) -> Application:
    """A program by the name of its folder, with the file it runs as and its identifier."""
    about: dict[str, Any] = {}
    with contextlib.suppress(OSError, ValueError, plistlib.InvalidFileException):
        about = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    runs, package = str(about.get("CFBundleExecutable") or ""), str(about.get("CFBundleIdentifier") or "")
    return Application(app.stem.casefold(), app.stem, str(app), called(package, runs), package)


# The name under which a shut down for later waits.
_WAITS = "nexus-leaves"


def _stays() -> bool:
    """Take back a shut down that was set for later. Says whether there was one."""
    import psutil

    there = False
    for process in psutil.process_iter(["cmdline"]):
        if (process.info["cmdline"] or [""])[-1] == _WAITS:
            there = True
            with contextlib.suppress(psutil.Error):
                for one in (*process.children(recursive=True), process):
                    one.kill()
    return there


def _last(said: str) -> str:
    return said.splitlines()[-1].strip() if said.strip() else ""


def _on_the_path(folders: "tuple[str, ...] | list[str]") -> None:
    there = [folder for folder in os.environ.get("PATH", "").split(":") if folder]
    new = [folder for folder in folders if folder and folder not in there]
    os.environ["PATH"] = ":".join([*there, *new])


def _as_the_shell_has_it() -> None:
    """A program that was started from the Dock knows the folders of the system and no others. `npm`, `git` and `code` are
    in some that the shell of the user adds when it starts. So it is asked, once."""
    shell = os.environ.get("SHELL") or "/bin/zsh"
    try:
        done = subprocess.run(
            [shell, "-ilc", _SAYS_ITS_PATH],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
            start_new_session=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.info("The shell did not say where its programs are: %s", error)
        return
    if found := re.search(r"^nexus-path=(.+)$", done.stdout.decode(errors="replace"), re.MULTILINE):
        _on_the_path(found[1].strip().split(":"))
