"""Opening applications, addresses and folders."""

from pathlib import Path

from nexus.application.say import say
from nexus.domain.language.known import program_of
from nexus.domain.language.names import Named, Names
from nexus.domain.language.text import keys
from nexus.domain.language.types import Kind, Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.hosts import Application, HostError
from nexus.infrastructure.probes import probe_address
from nexus.security.places import Forbidden
from nexus.security.policy import Scope
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


class AppParams(Params):
    app: str


class AppOpen(Tool[AppParams]):
    name = "app.open"
    instant = True
    risk = Risk.LOW
    summary = "Open an application that is installed on this computer, by its name: Chrome, Spotify, Calculator."
    params = AppParams
    offered = True

    @staticmethod
    def _meant(params: AppParams, box: Toolbox) -> list[Application]:
        """The application, by its place in the system's list or by a name people call it."""
        exact = [app for app in box.applications if app.id == params.app]
        if exact:
            return exact
        names = Names(
            Named.of(Kind.APP, app.id, app.name, [known.name, *known.also] if known else [])
            for app in box.applications
            for known in [program_of(app.file, app.package, app.name)]
        )
        found = {match.named.id for match in names.matches(list(keys(params.app)))}
        return [app for app in box.applications if app.id in found]

    def title(self, params: AppParams, box: Toolbox, language: Language) -> str:
        found = self._meant(params, box)
        return say(self.name, language, name=found[0].name if found else params.app)

    def scope(self, params: AppParams, box: Toolbox) -> Scope:
        found = self._meant(params, box)
        forbidden = None
        if not found:
            forbidden = "This application is not installed"
        elif len(found) > 1:
            forbidden = "Several applications fit this name: " + ", ".join(app.name for app in found[:5])
        return Scope(
            key=f"app:{found[0].id if found else params.app}",
            label=found[0].name if found else params.app,
            forbidden=forbidden,
        )

    async def run(self, params: AppParams, box: Toolbox) -> Outcome:
        app = next(iter(self._meant(params, box)), None)
        if app is None:
            raise ToolError("This application is not installed any more.")
        try:
            await box.host.launch(app)
        except HostError as error:
            raise ToolError(str(error)) from error
        return Outcome(summary=f"Opened {app.name}", facts=[Fact(key="fact.opened", values={"name": app.name})])


class WebParams(Params):
    address: str
    label: str = ""


class WebOpen(Tool[WebParams]):
    name = "web.open"
    instant = True
    risk = Risk.LOW
    summary = "Show a web page to the user: open an http or https address in their browser. It reads nothing back."
    params = WebParams
    offered = True
    sends = True

    def title(self, params: WebParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, name=params.label or _short(params.address))

    def scope(self, params: WebParams, box: Toolbox) -> Scope:
        host = _short(params.address).split("/")[0]
        safe = params.address.startswith(("http://", "https://"))
        return Scope(
            key=f"web:{host}",
            label=host,
            forbidden=None if safe else "Only web addresses can be opened",
        )

    async def run(self, params: WebParams, box: Toolbox) -> Outcome:
        try:
            await box.host.open_address(params.address)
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
    offered = True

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
