"""Opening applications, addresses, files and folders."""

from pathlib import Path

from pydantic import Field
from rapidfuzz import fuzz, process

from nexus.application.say import say
from nexus.domain.language.known import OF_A_PROGRAM, program_of
from nexus.domain.language.names import Named, Names
from nexus.domain.language.text import fold, keys
from nexus.domain.language.types import Kind, Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import Application, HostError
from nexus.infrastructure.probes import probe_address
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


def installed(name: str, box: Toolbox) -> list[Application]:
    """The applications with this name: their place in the system's list, or what people call them."""
    exact = [app for app in box.applications if app.id == name]
    if exact:
        return exact
    names = Names(
        Named.of(Kind.APP, app.id, app.name, [known.name, *known.also] if known else [])
        for app in box.applications
        for known in [program_of(app.file, app.package, app.name)]
    )
    found = {match.named.id for match in names.matches(list(keys(name)))}
    return [app for app in box.applications if app.id in found]


def program_named(file: str, box: Toolbox) -> str:
    """What people call the program of this file: “msedge” is Microsoft Edge."""
    stem = file.casefold().removesuffix(".exe")
    known = program_of(stem, "", "")
    there = next((app.name for app in box.applications if app.file and app.file.removesuffix(".exe") == stem), "")
    there = there or (known.name if known else "")
    return there or file[:1].upper() + file[1:]


# What a model reads about the parameter that names a browser.
NAMED = "the browser the user named, like Chrome. Else empty: the one they use for everything"


def browser_named(name: str, box: Toolbox) -> Application | None:
    """The browser with this name. None for no name: then it is the one the user has chosen for everything."""
    if not name.strip():
        return None
    browsers = [
        app
        for app in box.applications
        if (known := program_of(app.file, app.package, app.name)) and known.role == "browser"
    ]
    found = next((app for app in installed(name, box) if app in browsers), None)
    if found is None:
        here = ", ".join(app.name for app in browsers) or "none that NEXUS knows"
        raise ToolError(f"{name.strip()} is not a browser on this computer. Browsers here: {here}.")
    return found


class AppParams(Params):
    app: str


def _sounds_like(name: str, box: Toolbox) -> str:
    """The programs whose names are the nearest: what was heard may be one of them, written another way."""
    names = {app.name: fold(app.name) for app in box.applications}
    near = [found[2] for found in process.extract(fold(name), names, scorer=fuzz.WRatio, limit=4, score_cutoff=60)]
    return f" The nearest names here: {', '.join(near)}." if near else ""


class AppOpen(Tool[AppParams]):
    name = "app.open"
    instant = True
    risk = Risk.LOW
    summary = "Open an application that is installed on this computer, by its name: Chrome, Spotify, Calculator."
    params = AppParams
    offered = True

    def title(self, params: AppParams, box: Toolbox, language: Language) -> str:
        found = installed(params.app, box)
        return say(self.name, language, name=found[0].name if found else params.app)

    def scope(self, params: AppParams, box: Toolbox) -> Scope:
        found = installed(params.app, box)
        return Scope(
            key=f"app:{found[0].id if found else params.app}",
            label=found[0].name if found else params.app,
        )

    async def run(self, params: AppParams, box: Toolbox) -> Outcome:
        found = installed(params.app, box)
        if not found:
            raise ToolError(f"No program on this computer is called “{params.app}”.{_sounds_like(params.app, box)}")
        if len(found) > 1:
            raise ToolError(f"Several fit “{params.app}”: " + ", ".join(app.name for app in found[:5]) + ". Give one.")
        app = found[0]
        try:
            await box.host.launch(app)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Opened {app.name}", facts=[Fact(key="fact.opened", values={"name": app.name})])


class WebParams(Params):
    address: str
    label: str = ""
    browser: str = Field(default="", description=NAMED)


class WebOpen(Tool[WebParams]):
    name = "web.open"
    instant = True
    risk = Risk.LOW
    summary = (
        "Show a web page to the user: open an http or https address in their browser. It reads nothing back. To go on "
        "in that page, to search there, press something or write, read the window of the browser with window_read "
        "afterwards, when you have that tool."
    )
    params = WebParams
    offered = True
    sends = True

    def title(self, params: WebParams, box: Toolbox, language: Language) -> str:
        name = params.label or _short(params.address)
        if params.browser:
            found = installed(params.browser, box)
            return say("project.open", language, name=name, app=found[0].name if found else params.browser)
        return say(self.name, language, name=name)

    def scope(self, params: WebParams, box: Toolbox) -> Scope:
        host = _short(params.address).split("/")[0]
        safe = params.address.startswith(("http://", "https://", *OF_A_PROGRAM))
        return Scope(
            key=f"web:{host}",
            label=host,
            forbidden=None if safe else "Only web addresses can be opened",
        )

    async def run(self, params: WebParams, box: Toolbox) -> Outcome:
        try:
            await box.host.open_address(params.address, browser_named(params.browser, box))
        except HostError as error:
            raise ToolError(str(error)) from error
        name = params.label or _short(params.address)
        return Outcome(
            summary=f"Opened {params.address}",
            facts=[Fact(key="fact.opened", values={"name": name})],
        )

    async def verify(self, params: WebParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        # Only a local page is checked. Requesting a public one twice would be rude and slow.
        if "://localhost" in params.address or "://127.0.0.1" in params.address:
            return [await probe_address(params.address)]
        return []


def _short(address: str) -> str:
    return address.removeprefix("https://").removeprefix("http://").rstrip("/")


class FolderParams(Params):
    path: str


class FolderOpen(Tool[FolderParams]):
    name = "folder.open"
    instant = True
    risk = Risk.LOW
    summary = "Show a folder, or the folder a file is in, in the file manager."
    params = FolderParams

    def title(self, params: FolderParams, box: Toolbox, language: Language) -> str:
        known = box.places.known(params.path)
        return say(self.name, language, name=known.name if known else params.path)

    def scope(self, params: FolderParams, box: Toolbox) -> Scope:
        try:
            path = box.places.locate(params.path)
        except Forbidden as error:
            return Scope(key=f"folder:{params.path}", label=params.path, forbidden=str(error))
        return Scope(key=f"folder:{path}", label=str(path))

    async def run(self, params: FolderParams, box: Toolbox) -> Outcome:
        path: Path = box.places.locate(params.path)
        if not path.exists():
            raise ToolError(f"{path} does not exist.")
        folder = path if path.is_dir() else path.parent
        try:
            await box.host.open_path(folder)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(
            summary=f"Opened {folder}",
            facts=[Fact(key="fact.opened", values={"name": folder.name or str(folder)})],
        )


# What a double click shows and does not run: writing, tables, pictures, sound and video. A document that is made to
# bring programs of its own (`.docm`) is none of them.
_TO_LOOK_AT = frozenset(
    [
        *(".pdf", ".txt", ".md", ".rtf", ".doc", ".docx", ".odt", ".csv", ".tsv", ".xls", ".xlsx", ".ods", ".ppt"),
        *(".pptx", ".odp", ".epub", ".json", ".xml", ".yaml", ".yml", ".toml", ".log", ".htm", ".html", ".srt", ".ics"),
        *(".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff", ".heic", ".ico"),
        *(
            ".mp3",
            ".wav",
            ".flac",
            ".ogg",
            ".m4a",
            ".aac",
            ".wma",
            ".mp4",
            ".mkv",
            ".avi",
            ".mov",
            ".webm",
            ".wmv",
            ".m4v",
        ),
    ]
)


def to_look_at(path: Path) -> bool:
    """Whether a file only shows something when it is opened. Any other could be a program."""
    return path.is_file() and path.suffix.casefold() in _TO_LOOK_AT


class FilesOpen(FolderOpen):
    """The same for a file: what can only be looked at opens in its own program."""

    name = "files.open"
    summary = (
        "Show the user a file on the screen, the way a double click does: a PDF, a picture, a song, a video, a web page "
        "they made. Or show a folder in the file manager. You read nothing from it."
    )
    offered = True

    def title(self, params: FolderParams, box: Toolbox, language: Language) -> str:
        known = box.places.known(params.path)
        return say(self.name, language, name=known.name if known else Path(params.path).name or params.path)

    async def run(self, params: FolderParams, box: Toolbox) -> Outcome:
        path = box.places.locate(params.path)
        if not path.is_file():
            return await super().run(params, box)
        if not to_look_at(path):
            raise ToolError(
                f"{path.name} is not something to look at, so NEXUS does not open it. Show its folder with this tool, "
                "and the user decides."
            )
        try:
            await box.host.open_path(path)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Opened {path.name}", facts=[Fact(key="fact.opened", values={"name": path.name})])
