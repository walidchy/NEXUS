"""Stand-ins for the operating system, other applications and language models."""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from nexus.infrastructure.hands import Control, Hands, Window
from nexus.infrastructure.hosts import Application, Host, HostError, Turned
from nexus.infrastructure.web import Page, Result, Video, Web, WebError
from nexus.phone import messages
from nexus.phone.network import Card, Network
from nexus.providers.base import Call, LanguageModel, ModelError, Offer, Turn


class FakeHost(Host):
    name = "test"

    def __init__(self) -> None:
        self.opened: list[str] = []
        self.started: list[str] = []
        self.refuse: str | None = None
        self.volume = 50
        self.media: list[str] = []
        self.controlled: list[tuple[str, str]] = []
        self.switches = {
            "shade": "light mode",
            "wifi": "wifi on",
            "bluetooth": "bluetooth on",
            "wallpaper": "wallpaper",
        }
        self.bright = 60
        # The browser that was named for each address, or nothing.
        self.browsers: list[str] = []

    def editor(self, chosen: str = "auto") -> tuple[str, str] | None:
        return "/usr/bin/code", "VS Code"

    async def spawn(self, argv: list[str], cwd: Path | None = None) -> int:
        self.opened.append(argv[-1])
        return 4242

    async def open_address(self, address: str, browser: Application | None = None) -> None:
        self.opened.append(address)
        self.browsers.append(browser.name if browser else "")

    async def start_with(self, application: Application, what: str) -> None:
        self.opened.append(f"{application.id} {what}")

    async def open_path(self, path: Path) -> None:
        self.opened.append(str(path))

    def applications(self) -> list[Application]:
        return [Application("google chrome", "Google Chrome", "chrome"), Application("spotify", "Spotify", "spotify")]

    async def launch(self, application: Application) -> None:
        self.opened.append(application.id)

    async def start_service(self, service: str) -> str:
        if self.refuse:
            raise HostError(self.refuse)
        self.started.append(service)
        return service

    async def stop_service(self, service: str) -> str:
        self.started.append(f"stop {service}")
        return service

    async def set_volume(self, action: str, amount: float) -> int | None:
        if action == "set":
            self.volume = max(0, min(100, round(amount)))
            return self.volume
        if action == "change":
            self.volume = max(0, min(100, self.volume + round(amount)))
            return None
        self.media.append(action)
        return None

    async def media_key(self, action: str) -> None:
        self.media.append(action)

    async def open_mail(self, address: str) -> None:
        self.opened.append(address)

    async def control(self, action: str, value: str = "") -> Turned:
        if self.refuse:
            raise HostError(self.refuse)
        self.controlled.append((action, value))
        said, kind = f"{action} {value}".strip(), "shade" if action.endswith(" mode") else action.partition(" ")[0]
        if action == "brightness":
            was, self.bright = self.bright, max(0, min(100, int(value) + (self.bright if value[0] in "+-" else 0)))
            return Turned(said, True, (action, str(was)), self.bright)
        if kind not in self.switches:
            return Turned(said, True)
        before, self.switches[kind] = self.switches[kind], action
        return Turned(said, True, (before, ""))


class FakeHands(Hands):
    """One window with a few controls. The mouse can be made to move."""

    def __init__(self) -> None:
        self.window = Window(7, "Draft - Mail", "mail")
        self.items = [
            Control(1, "Save draft", "button", left=10, top=10, width=80, height=20),
            Control(2, "Send", "button", left=100, top=10, width=60, height=20),
            Control(3, "Subject", "edit", left=10, top=40, width=300, height=20),
            Control(4, "Attach", "button", enabled=False, left=200, top=10, width=60, height=20),
        ]
        self.done: list[tuple[str, str]] = []
        self.mouse = (0, 0)
        self.moves = 0
        self.open = [self.window, Window(8, "Inbox - Chrome", "chrome")]
        # Windows of programs that ask about unsaved work before they close.
        self.unsaved: set[int] = set()

    def windows(self) -> list[Window]:
        return list(self.open)

    def controls(self, window: int) -> list[Control]:
        return self.items

    def show(self, window: int, state: str) -> None:
        self.done.append((state, str(window)))

    def close(self, window: int) -> None:
        self.done.append(("close", str(window)))
        self.open = [one for one in self.open if one.id != window or one.id in self.unsaved]

    def press(self, window: int, control: Control) -> None:
        self.done.append(("press", control.name))

    def write(self, window: int, text: str, control: Control | None) -> None:
        self.done.append(("write", text))

    def fill(self, window: int, text: str, control: Control, after: bool = False) -> None:
        self.done.append(("fill", text))

    def keys(self, window: int, combination: str) -> None:
        self.done.append(("keys", combination))

    def scroll(self, window: int, amount: int) -> None:
        self.done.append(("scroll", str(amount)))

    def pointer(self) -> tuple[int, int]:
        self.mouse = (self.mouse[0] + self.moves, self.mouse[1])
        return self.mouse


Use = tuple[str, dict[str, Any]]


class ScriptedModel(LanguageModel):
    """A model that uses tools, played from a script: each entry is one turn, either words or uses of tools.

    An entry may also be a function of the turns so far, for a model that reacts to what it is told, or an error, alone
    or after some words.
    """

    label = called = "Scripted model"
    private = True

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.asked: list[list[Turn]] = []
        self.offered: list[list[str]] = []
        # Whether each turn was for a voice, and whether nothing was left to do in it but talk.
        self.manner: list[tuple[bool, bool]] = []
        self.fail: str | ModelError | None = None
        # Set to make every turn wait, so that a test can cancel while the model thinks.
        self.slow = 0.0
        # Seconds between two words, for a model that writes slowly, and how many words it has written.
        self.pace, self.written = 0.0, 0

    async def ready(self) -> bool:
        return True

    async def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        self.asked.append([dict(turn) for turn in turns])  # type: ignore[misc]
        self.offered.append([tool["name"] for tool in tools])
        self.manner.append((spoken, last))
        if self.fail:
            raise self.fail if isinstance(self.fail, ModelError) else ModelError(self.fail)
        if self.slow:
            await asyncio.sleep(self.slow)
        act = self.script.pop(0) if self.script else "Nothing more to say."
        if callable(act):
            act = act(turns)
        if isinstance(act, ModelError):
            raise act
        if isinstance(act, str):
            for piece in act.split(" "):
                await asyncio.sleep(self.pace)
                self.written += 1
                yield piece + " "
            return
        if act and isinstance(act[0], str):  # a thought, and then the tools
            yield act[0]
            act = act[1:]
        if act and isinstance(act[0], ModelError):
            raise act[0]
        for number, (name, arguments) in enumerate(act):
            yield Call(id=f"call_{len(self.asked)}_{number}", name=name, arguments=arguments)

    def results(self) -> list[str]:
        """What the tools answered, as the model read it the last time it was asked."""
        return [turn["content"] for turn in self.asked[-1] if turn["role"] == "tool"]


class ScriptedService(ScriptedModel):
    """The same, somewhere else: a service that needs no help."""

    label, called = "Claude Haiku 5.5", "Claude"
    private = needs_help = False


class SeeingService(ScriptedService):
    """A service that is shown pictures as well."""

    sees = True


class FakeWeb(Web):
    """A web of a few pages that the test wrote. Nothing leaves the computer."""

    def __init__(self, pages: dict[str, str] | None = None, results: list[Result] | None = None) -> None:
        self.pages, self.results = pages or {}, results or []
        self.fetched: list[str] = []
        self.searched: list[str] = []
        self.watched: list[str] = []
        self.found: list[Video] | None = None
        # What services answer, by how their address begins.
        self.answers: dict[str, str] = {}

    async def close(self) -> None:
        return None

    async def fetch(self, url: str) -> Page:
        self.fetched.append(url)
        if url not in self.pages:
            raise WebError("example.org answered with an error (404).")
        return Page(url, "A page", self.pages[url])

    async def data(self, url: str, most: int = 0) -> str:
        self.fetched.append(url)
        found = next((text for begins, text in self.answers.items() if url.startswith(begins)), None)
        if found is None:
            raise WebError(f"{urlsplit(url).hostname} cannot be reached.")
        return found

    async def search(self, query: str, limit: int = 6) -> list[Result]:
        self.searched.append(query)
        return self.results[:limit]

    async def videos(self, wanted: str) -> list[Video]:
        """One for every wish, or what the test put there."""
        self.watched.append(wanted)
        found = [Video("dQw4w9WgXcQ", f"{wanted} (Official Video)", "Somebody")]
        return found if self.found is None else self.found


# -- phone link ---------------------------------------------------------------------------------


class FakeNetwork(Network):
    """A computer whose connections are what the test says they are."""

    def __init__(self, *cards: Card, routers: dict[str, str] | None = None) -> None:
        self.found = list(cards)
        self.routers = routers if routers is not None else {card.name: "aa:bb:cc:00:00:01" for card in cards}
        # What Windows was told about the network: True for one's own, False for a public place.
        self.own: bool | None = True
        self.asked = 0

    def cards(self) -> list[Card]:
        return list(self.found)

    def usual(self) -> Card | None:
        return self.found[0] if self.found else None

    def router(self, card: Card) -> str | None:
        return self.routers.get(card.name)

    def shared(self, card: Card) -> bool | None:
        self.asked += 1
        return self.own


HOME = Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")
CAFE = Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")
OFFICE = Card("Ethernet", "10.4.0.7", "10.4.0.0/16")


class FakeGate:
    """Says where a connection came from, without a network."""

    def __init__(self) -> None:
        self.origin: str | None = "192.168.1.50"

    def came_from(self, port: int) -> str | None:
        return self.origin


class FakeOpen:
    """What `listen` gives back: the application that would be served, and whether it still is."""

    def __init__(self, application: Any, card: Card, port: int, context: Any) -> None:
        self.address, self.port, self.context = card.address, port, context
        self.gate = FakeGate()
        self.app = application(self.gate)
        self.alive = True

    async def close(self) -> None:
        self.alive = False


class FakeListen:
    def __init__(self) -> None:
        self.opened: list[FakeOpen] = []
        self.taken: set[int] = set()

    async def __call__(self, application: Any, card: Card, port: int, context: Any) -> FakeOpen:
        if port in self.taken:
            raise OSError("The port is taken")
        self.opened.append(FakeOpen(application, card, port, context))
        return self.opened[-1]

    @property
    def door(self) -> FakeOpen:
        """The last thing that was opened with a certificate."""
        return next(found for found in reversed(self.opened) if found.context is not None)

    @property
    def welcome(self) -> FakeOpen:
        return next(found for found in reversed(self.opened) if found.context is None)


class FakePhone:
    """What the page does with WebCrypto, done with the same numbers."""

    def __init__(self, name: str = "Walid's iPhone") -> None:
        self.name = name
        self.id = "phone_0123456789ab"
        self.door = ""
        self.number = 0
        self._key = ec.generate_private_key(ec.SECP256R1())
        self.raw = self._key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        self.key = messages.encode(self.raw)

    def sign(self, message: bytes) -> bytes:
        r, s = decode_dss_signature(self._key.sign(message, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    def header(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        *,
        at: int | None = None,
        number: int | None = None,
        door: str | None = None,
    ) -> dict[str, str]:
        moment = int(time.time() * 1000) if at is None else at
        if number is None:
            self.number = number = max(moment, self.number + 1)
        blank = messages.Stamp(self.id, moment, number, b"")
        said = messages.signed(self.door if door is None else door, blank, method, path, body)
        return {"authorization": f"NEXUS-PHONE {self.id}.{moment}.{number}.{messages.encode(self.sign(said))}"}
