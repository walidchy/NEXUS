"""Turns the door on and off, keeps it where it belongs, and tells the window what is going on.

Off is the state it starts in and returns to. While it is off nothing listens on the network, and nothing of
what is below runs, apart from a look every few seconds at whether that is still so.
"""

import asyncio
import contextlib
import hashlib
import logging
import socket
import time
from collections.abc import Awaitable, Callable, Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, get_args

import uvicorn
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import ASGIApp

from nexus.application.bus import Bus
from nexus.domain.clock import now, stamp
from nexus.infrastructure import hardware
from nexus.infrastructure.database.repositories import Notifications, Phones, SettingsTable
from nexus.phone.door import Door
from nexus.phone.gate import Gate
from nexus.phone.identity import Identity, IdentityError
from nexus.phone.messages import encode
from nexus.phone.network import Card, Network
from nexus.phone.orders import Orders
from nexus.phone.pairing import Pairing, Request
from nexus.phone.parcels import Declined, Parcels
from nexus.phone.speech import Speech
from nexus.phone.welcome import Welcome
from nexus.security.audit import AuditTrail
from nexus.security.keychain import LOCKED
from nexus.security.secrets import SecretStore

log = logging.getLogger(__name__)
PHONES = 8
# How long the page with the certificate stays up while somebody adds a phone.
WELCOME = 900.0
_SECRET = "phone_authority"  # noqa: S105 - the name under which the key is kept, not the key
_EVERY = 5.0
# Several files that a phone sends together are told of together: this long after the last of them.
_TOGETHER = 1.5
# How long an answer of the system about a network is believed: asking starts a program each time.
_BELIEVED = {True: 300.0, False: 10.0, None: 300.0}
State = Literal["off", "on", "no_network", "public", "elsewhere", "port", "identity", "locked"]
# What a phone may be allowed besides watching. Without the first there is none of the others.
May = Literal["order", "power", "files"]
_WORDS: dict[State, str] = {
    "off": "",
    "on": "",
    "no_network": "This computer is not on a home or office network right now.",
    "public": (
        "Windows treats this network as a public place, so Phone Link stays closed on it. If this is your own network, "
        "tell Windows: Properties, then Private network. Not on the Wi-Fi of a café, a school or a hotel."
    ),
    "elsewhere": "This is another network than the one where Phone Link was turned on. It stays closed here.",
    "port": "Another program is using the port of Phone Link.",
    "identity": "The key of the certificate is not in the credential store of this computer any more.",
    "locked": LOCKED.format(what="the key of its certificate"),
}


class LinkError(ValueError):
    """What was asked cannot be done now. The words are for the user."""


class Kept(BaseModel):
    """What stays between starts. The key of the certificate is not here: it is in the credential store."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = False
    port: int = Field(default=8722, ge=1024, le=49150)
    identity: dict[str, str] | None = None
    # The network on which the door was turned on, as a digest.
    home: str | None = None
    # The last day each phone was announced, so the announcement comes once a day.
    announced: dict[str, str] = Field(default_factory=dict)


class PhoneRow(BaseModel):
    id: str
    name: str
    paired_at: str
    seen_at: str | None
    connected: bool
    # What it may do besides watching.
    may: list[May]


class Asking(BaseModel):
    name: str
    address: str
    digits: str


class PairingView(BaseModel):
    state: str
    page: str
    code: str
    seconds: int
    tries: int
    request: Asking | None


class WelcomeView(BaseModel):
    page: str
    seconds: int


class View(BaseModel):
    """Everything the window shows about Phone Link."""

    # Goes up with every change. An answer that was on its way while something changed is older than the
    # news of that change, and a window must not let the older one win.
    revision: int = 0
    enabled: bool = False
    state: State = "off"
    problem: str = ""
    address: str | None = None
    port: int = 8722
    card: str | None = None
    # Recognised by its router. Without one, only by its range of addresses, which other networks share.
    exact: bool = False
    fingerprint: str | None = None
    # The key could not be put in the credential store of the system: it lasts until NEXUS closes.
    kept: bool = True
    phones: list[PhoneRow] = Field(default_factory=list)
    welcome: WelcomeView | None = None
    pairing: PairingView | None = None


class _Inner(uvicorn.Server):
    """A server inside the service. The service listens for Ctrl+C, not this."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


class Open(Protocol):
    """Something that listens on the network, as the link sees it."""

    address: str
    port: int

    @property
    def alive(self) -> bool: ...

    async def close(self) -> None: ...


Listen = Callable[[Callable[[Gate], ASGIApp], Card, int, Any | None], Awaitable[Open]]


@dataclass
class Listening:
    """One server on this computer only, and the gate in front of it on the network."""

    gate: Gate
    server: _Inner
    task: "asyncio.Task[None]"
    address: str
    port: int

    @property
    def alive(self) -> bool:
        return not self.task.done()

    async def close(self) -> None:
        await self.gate.close()
        self.server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError, Exception):
            async with asyncio.timeout(6):
                await self.task
        if not self.task.done():
            self.task.cancel()


async def listen(application: Callable[[Gate], ASGIApp], card: Card, port: int, context: Any | None) -> Open:
    """Raises OSError when the port on the network is taken."""
    gate = Gate(card.holds)
    inside = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    inside.bind(("127.0.0.1", 0))
    config = uvicorn.Config(
        application(gate),
        log_config=None,
        access_log=False,
        lifespan="off",
        http="h11",
        ws="none",
        # Everything arrives from this computer, through the gate. A header that claims another origin is a lie.
        proxy_headers=False,
        server_header=False,
        timeout_keep_alive=5,
        timeout_graceful_shutdown=2,
        limit_concurrency=64,
        h11_max_incomplete_event_size=16 * 1024,
        ssl_context_factory=(lambda _config, _default: context) if context is not None else None,
    )
    server = _Inner(config)
    task = asyncio.create_task(server.serve(sockets=[inside]), name="phone door")
    listening = Listening(gate, server, task, card.address, port)
    try:
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    raise OSError("The server behind the door did not start.")
                await asyncio.sleep(0.01)
        await gate.open(card.address, port, ("127.0.0.1", inside.getsockname()[1]))
    except BaseException:
        await listening.close()
        raise
    return listening


def _allowed(may: Collection[str]) -> list[May]:
    """What of this counts: who may not give orders may only watch."""
    return [one for one in get_args(May) if one in may] if "order" in may else []


class PhoneLink:
    def __init__(
        self,
        table: SettingsTable,
        phones: Phones,
        secrets: SecretStore,
        bus: Bus,
        audit: AuditTrail,
        notifications: Notifications,
        sight: Callable[[str, frozenset[str]], dict[str, Any]],
        orders: Orders,
        parcels: Parcels,
        speech: Speech,
        network: Network | None = None,
        computer: str | None = None,
        listen: Listen = listen,
        tray: Callable[[bool, int], None] = lambda _open, _watching: None,
    ) -> None:
        self._table, self.phones, self._secrets, self.bus = table, phones, secrets, bus
        self._audit, self._notifications = audit, notifications
        # What a phone is shown, by its id and what it may do. And how it gives an order.
        self.sight, self.orders, self.parcels, self.speech = sight, orders, parcels, speech
        # Files that have come and are not told of yet, by the phone they came from.
        self._came: dict[str, list[Path]] = {}
        self._soon: dict[str, asyncio.TimerHandle] = {}
        self._network, self._listen, self._tray = network or Network(), listen, tray
        self.computer = computer or hardware.name()
        self._kept = Kept.model_validate(table.get("phone") or {})
        self._identity: Identity | None = None
        self._kept_safely = True
        self._state: State = "off"
        self._card: Card | None = None
        self._exact = False
        self._door: Open | None = None
        self._shared: tuple[str, bool | None, float] | None = None
        self._welcome: tuple[Open, Welcome, float] | None = None
        self.pairing: Pairing | None = None
        # Windows the desk has answered and closed. The phone that asked may not have heard the answer yet.
        self._answered: list[Pairing] = []
        self._joined: dict[str, list[asyncio.Event]] = {}
        self._revision = 0
        self._lock = asyncio.Lock()

    # -- what the window sees ---------------------------------------------------------------------

    @property
    def door(self) -> str:
        return self._identity.door if self._identity else ""

    @property
    def view(self) -> View:
        pairing = welcome = None
        on = self._door is not None
        if self.pairing is not None and on and self._door is not None:
            asked = self.pairing.request
            pairing = PairingView(
                state=self.pairing.state,
                # What follows # stays in the phone: it is never sent, not even to this computer.
                page=f"https://{self._door.address}:{self._door.port}/#{self.pairing.shown}",
                code=self.pairing.shown,
                seconds=round(self.pairing.left),
                tries=self.pairing.tries,
                request=Asking(name=asked.name, address=asked.address, digits=asked.digits) if asked else None,
            )
        if self._welcome is not None:
            listening, page, until = self._welcome
            welcome = WelcomeView(
                page=f"http://{listening.address}:{listening.port}/{page.ticket}",
                seconds=max(0, round(until - time.monotonic())),
            )
        return View(
            revision=self._revision,
            enabled=self._kept.enabled,
            state=self._state,
            problem=_WORDS[self._state],
            address=self._door.address if self._door else None,
            port=self._kept.port,
            card=self._card.name if self._card and on else None,
            exact=self._exact,
            fingerprint=self._identity.fingerprint if self._identity else None,
            kept=self._kept_safely,
            phones=[
                PhoneRow(
                    id=row["id"],
                    name=row["name"],
                    paired_at=row["paired_at"],
                    seen_at=row["seen_at"],
                    connected=bool(self._joined.get(row["id"])),
                    may=_allowed(row["permissions"]),
                )
                for row in self.phones.all()
            ],
            welcome=welcome,
            pairing=pairing,
        )

    def changed(self) -> None:
        self._revision += 1
        self.bus.publish("phone.changed", self.view)
        self._tray(self._door is not None, len(self._joined))

    # -- on and off -------------------------------------------------------------------------------

    async def turn_on(self) -> View:
        """Open the door on the network this computer is on now, and remember that network."""
        async with self._lock:
            identity = self._load() or self._create()
            card = await asyncio.to_thread(self._network.usual)
            if card is None:
                raise LinkError(_WORDS["no_network"])
            mark = await asyncio.to_thread(self._network.mark, card, identity.door)
            self._shared = None  # the user may just have told Windows something new about this network
            self._kept.enabled, self._kept.home = True, mark.value
            self._save()
            await self._settle()
            self._audit.write("phone.on", {"card": card.name, "address": card.address, "state": self._state})
        self.changed()
        if self._state == "port":
            raise LinkError(f"Port {self._kept.port} is used by another program on this computer.")
        return self.view

    async def turn_off(self) -> View:
        """Close everything, now. Phones stay paired, and find the door again when it is turned on."""
        async with self._lock:
            was = self._kept.enabled
            self._kept.enabled = False
            self._save()
            await self._settle()
            if was:
                self._audit.write("phone.off", {})
        self.changed()
        return self.view

    async def run(self) -> None:
        """Keep the door in step with the network: a laptop moves, and an address changes."""
        while True:
            try:
                before = self.view
                async with self._lock:
                    await self._settle()
                if self.view != before:
                    self.changed()
            except Exception:
                log.exception("Phone Link could not be brought in step with the network")
            await asyncio.sleep(_EVERY)

    async def close(self) -> None:
        for later in self._soon.values():
            later.cancel()
        async with self._lock:
            await self._shut()

    async def _settle(self) -> None:
        """Listen exactly when it should: turned on, a certificate, and the network it was turned on for."""
        self._tick()
        if self._welcome is not None and time.monotonic() >= self._welcome[2]:
            await self._close_welcome()
        if not self._kept.enabled:
            await self._shut()
            self._state = "off"
            return
        try:
            identity = self._load()
        except LinkError:
            identity = None
        if identity is None:
            await self._shut()
            self._state = "locked" if self._secrets.locked(_SECRET) else "identity"
            return
        card = await asyncio.to_thread(self._network.usual)
        if card is None:
            await self._shut()
            self._state = "no_network"
            return
        mark = await asyncio.to_thread(self._network.mark, card, identity.door)
        if mark.value != self._kept.home:
            await self._shut()
            self._state = "elsewhere"
            return
        if await self._is_public(card):
            await self._shut()
            self._state = "public"
            return
        self._card, self._exact = card, mark.exact
        here = (card.address, self._kept.port)
        if self._door is not None and (self._door.address, self._door.port) == here and self._door.alive:
            self._state = "on"
            return
        await self._shut()
        try:
            context = identity.context(card.address)
            self._door = await self._listen(
                lambda gate: Door(self, gate.came_from, self._hosts(card, identity)), card, self._kept.port, context
            )
        except OSError:
            log.warning("Phone Link could not listen on %s:%s", card.address, self._kept.port, exc_info=True)
            self._state = "port"
            return
        self._state = "on"

    async def _is_public(self, card: Card) -> bool:
        """Whether the system was told that this network is a public place. Asked now and then, not every time."""
        known = self._shared
        if known is None or known[0] != card.name or time.monotonic() >= known[2]:
            shared = await asyncio.to_thread(self._network.shared, card)
            known = self._shared = (card.name, shared, time.monotonic() + _BELIEVED[shared])
        return known[1] is False

    def _hosts(self, card: Card, identity: Identity) -> frozenset[str]:
        return frozenset(f"{name}:{self._kept.port}" for name in (card.address, *identity.names))

    async def _shut(self) -> None:
        for stream in [event for events in self._joined.values() for event in events]:
            stream.set()
        await self._close_welcome()
        self.pairing, self._answered = None, []
        if self._door is not None:
            door, self._door = self._door, None
            await door.close()

    # -- the certificate --------------------------------------------------------------------------

    def _load(self) -> Identity | None:
        """The identity that is kept, if there is one. Raises when what is kept cannot be used."""
        if self._identity is not None or self._kept.identity is None:
            return self._identity
        secret = self._secrets.get(_SECRET)
        if not secret:
            raise LinkError(_WORDS["locked" if self._secrets.locked(_SECRET) else "identity"])
        try:
            self._identity = Identity.restore(self._kept.identity, secret)
        except IdentityError as error:
            raise LinkError(_WORDS["identity"]) from error
        return self._identity

    def _create(self) -> Identity:
        identity = Identity.create(self.computer)
        self._kept_safely = self._secrets.set(_SECRET, identity.secret)
        self._identity, self._kept.identity = identity, identity.public
        self._save()
        self._audit.write("phone.certificate", {"fingerprint": identity.fingerprint, "kept": self._kept_safely})
        return identity

    async def renew(self) -> View:
        """A new certificate. Every phone has to trust this computer again, and to be paired again."""
        async with self._lock:
            await self._shut()
            removed = self.phones.clear()
            self._identity, self._kept.identity, self._kept.announced = None, None, {}
            self._secrets.remove(_SECRET)
            identity = self._create()
            if self._kept.enabled:
                card = await asyncio.to_thread(self._network.usual)
                if card is not None:
                    # The mark of a network is made with the name of the door, and that name is new.
                    mark = await asyncio.to_thread(self._network.mark, card, identity.door)
                    self._kept.home = mark.value
                    self._save()
            self._audit.write("phone.certificate.renewed", {"phones_removed": removed})
            await self._settle()
        self.changed()
        return self.view

    # -- adding a phone ---------------------------------------------------------------------------

    async def open_welcome(self) -> View:
        """Put the certificate where a phone can fetch it, for as long as somebody is adding a phone."""
        async with self._lock:
            door, identity = self._door, self._identity
            if door is None or identity is None or self._card is None:
                raise LinkError("Turn Phone Link on first.")
            await self._close_welcome()
            page: list[Welcome] = []

            def application(gate: Gate) -> ASGIApp:
                page.append(Welcome(identity.certificate, self.computer, gate.came_from))
                return page[0]

            try:
                listening = await self._listen(application, self._card, self._kept.port + 1, None)
            except OSError as error:
                raise LinkError(f"Port {self._kept.port + 1} is used by another program on this computer.") from error
            self._welcome = (listening, page[0], time.monotonic() + WELCOME)
            self._audit.write("phone.welcome.opened", {})
        self.changed()
        return self.view

    async def close_welcome(self) -> View:
        async with self._lock:
            await self._close_welcome()
        self.changed()
        return self.view

    async def _close_welcome(self) -> None:
        if self._welcome is not None:
            listening, self._welcome = self._welcome[0], None
            await listening.close()

    def open_pairing(self) -> View:
        """A new code on the screen, for two minutes."""
        if self._door is None or self._identity is None:
            raise LinkError("Turn Phone Link on first.")
        if self.phones.count() >= PHONES:
            raise LinkError(f"{PHONES} phones are paired already. Remove one first.")
        self._put_away()
        self.pairing = Pairing(self._identity.door)
        self._audit.write("phone.pairing.opened", {})
        self.changed()
        return self.view

    def close_pairing(self) -> View:
        if self.pairing is not None:
            self._put_away()
            self.changed()
        return self.view

    def _put_away(self) -> None:
        """Take the code off the screen. An answer that was given stays for the phone that waits for it."""
        if self.pairing is not None and self.pairing.state in {"paired", "refused"}:
            self._answered.append(self.pairing)
        self.pairing = None

    def waited(self, token: str) -> Pairing | None:
        """The window in which the phone with this token asked, as long as it has something to hear."""
        found = [window for window in (self.pairing, *self._answered) if window is not None and window.waits(token)]
        return found[0] if found else None

    def asked(self, request: Request) -> None:
        """A phone gave the code. The desk is asked, and nothing is paired until it has answered."""
        self._audit.write("phone.pairing.asked", {"name": request.name, "address": request.address})
        self.changed()

    def refused(self, address: str, why: str) -> None:
        if why == "wrong":
            self._audit.write("phone.pairing.wrong_code", {"address": address})
        self.changed()

    def answer(self, yes: bool, may: Collection[May] = ()) -> View:
        """The click at the desk. Only this pairs a phone, and says what it may do besides watching."""
        window = self.pairing
        if window is None or window.request is None or window.state != "asked":
            raise LinkError("No phone is waiting for an answer any more.")
        request = window.request
        if not yes:
            window.answer(False)
            self._audit.write("phone.pairing.refused", {"name": request.name, "address": request.address})
            self.changed()
            return self.view
        if self.phones.count() >= PHONES:
            raise LinkError(f"{PHONES} phones are paired already. Remove one first.")
        phone = self.phones.add(request.name, encode(request.key), ["see", *_allowed(may)])
        if window.answer(True, phone["id"]) is None:
            # The two minutes ended between the click and here.
            self.phones.remove(phone["id"])
            raise LinkError("No phone is waiting for an answer any more.")
        self._audit.write(
            "phone.paired",
            {
                "phone": phone["id"],
                "name": request.name,
                "address": request.address,
                "key": hashlib.sha256(request.key).hexdigest()[:16],
                "may": phone["permissions"],
            },
        )
        self.changed()
        return self.view

    def _tick(self) -> None:
        self._answered = [window for window in self._answered if window.left > 0]
        if self.pairing is not None and self.pairing.tick():
            self.changed()

    # -- phones that are known --------------------------------------------------------------------

    def allow(self, id: str, may: Collection[May]) -> bool:
        """Say anew what a phone may do besides watching. It counts from its next message."""
        row, permissions = self.phones.get(id), ["see", *_allowed(may)]
        if row is None or not self.phones.allow(id, permissions):
            return False
        self._audit.write("phone.allowed", {"phone": id, "name": row["name"], "may": permissions})
        self.changed()
        return True

    def may(self, id: str, what: str) -> bool:
        """Whether this phone was allowed this at the desk, as it is now."""
        row = self.phones.get(id)
        return row is not None and what in _allowed(row["permissions"])

    def remove(self, id: str, by: Literal["desk", "phone"] = "desk") -> bool:
        """From this moment the key of that phone is worth nothing, and what it had open is closed."""
        row = self.phones.get(id)
        if row is None or not self.phones.remove(id):
            return False
        for stream in self._joined.get(id, []):
            stream.set()
        self._kept.announced.pop(id, None)
        self._save()
        self.parcels.forget(id)
        self._audit.write("phone.removed", {"phone": id, "name": row["name"], "by": by})
        self.changed()
        return True

    # -- files ------------------------------------------------------------------------------------

    def came(self, phone: dict[str, Any], file: Path) -> None:
        """A file of this phone is here. It is written down now, and told once the others that came with it are here."""
        id, size = str(phone["id"]), file.stat().st_size
        self._audit.write("phone.file", {"phone": id, "name": phone["name"], "file": file.name, "size": size})
        self._came.setdefault(id, []).append(file)
        self._tell_soon(id)

    def _tell_soon(self, id: str) -> None:
        if later := self._soon.pop(id, None):
            later.cancel()
        self._soon[id] = asyncio.get_running_loop().call_later(_TOGETHER, self._tell, id)

    def _tell(self, id: str) -> None:
        if self.parcels.busy(id):
            return self._tell_soon(id)
        self._soon.pop(id, None)
        files, phone = self._came.pop(id, []), self.phones.get(id)
        if not files or phone is None:
            return None
        self.orders.received(phone, files)
        sent = files[0].name if len(files) == 1 else f"{len(files)} files"
        note = self._notifications.add("phone", f"{phone['name']} sent {sent}", f"In {files[0].parent}")
        self.bus.publish("notification", note)
        return None

    def takers(self) -> list[dict[str, Any]]:
        """The phones that may take a file from this computer."""
        return [row for row in self.phones.all() if "files" in _allowed(row["permissions"])]

    def hand(self, file: Path, name: str = "", id: str = "") -> str:
        """Lay a file ready for a phone, and return its name: the one with this id, or this name, or the only one."""
        found = self.takers()
        if id and not any(row["id"] == id for row in found):
            raise LinkError("This phone may not take files. It can be allowed at the computer: Settings, Phone.")
        wanted = name.casefold().strip()
        mine = [row for row in found if (row["id"] == id if id else wanted in row["name"].casefold())]
        if not mine:
            raise LinkError("No phone may take files from this computer. It is allowed in Settings, under Phone.")
        if len(mine) > 1:
            raise LinkError(f"Say for which phone it is: {' or '.join(row['name'] for row in mine)}.")
        try:
            offer = self.parcels.offer(mine[0]["id"], file)
        except Declined as declined:
            raise LinkError(f"{file.name} is too large for a phone: 200 MB is the most.") from declined
        self._audit.write(
            "phone.offered", {"phone": mine[0]["id"], "name": mine[0]["name"], "file": str(file), "size": offer.size}
        )
        # Not a change of what the desk shows. The phone sees it with its next picture.
        self.bus.publish("phone.offered", {"phone": mine[0]["id"]})
        return str(mine[0]["name"])

    def taken(self, phone: dict[str, Any], id: str) -> None:
        """The phone has a file, or does not want it."""
        self.parcels.withdraw(str(phone["id"]), id)
        self.bus.publish("phone.offered", {"phone": phone["id"]})

    def joined(self, id: str) -> asyncio.Event:
        """A phone began to watch. What comes back is set when it has to stop."""
        gone = asyncio.Event()
        first = not self._joined.get(id)
        self._joined.setdefault(id, []).append(gone)
        today = stamp(now())[:10]
        if first and self._kept.announced.get(id) != today:
            # Once a day, so that a phone which watches is never a surprise, and never a nuisance.
            row = self.phones.get(id)
            name = row["name"] if row else "A phone"
            self._kept.announced[id] = today
            self._save()
            self._audit.write("phone.connected", {"phone": id, "name": name})
            told = "It can see what NEXUS is doing"
            told += ", and give orders." if row and "order" in row["permissions"] else "."
            note = self._notifications.add("phone", f"{name} is connected", told)
            self.bus.publish("notification", note)
        if first:
            self.changed()
        return gone

    def left(self, id: str, gone: asyncio.Event) -> None:
        streams = self._joined.get(id, [])
        if gone in streams:
            streams.remove(gone)
        if not streams and self._joined.pop(id, None) is not None:
            self.changed()

    def _save(self) -> None:
        self._table.set("phone", self._kept.model_dump(mode="json"))
