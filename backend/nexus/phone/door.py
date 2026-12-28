"""The few things a phone may ask for, and nothing else.

This is not a copy of the interface the window uses. It is a list, written out below, and whatever is not on
it does not exist: no route can be reached through it by guessing. The page itself says nothing about the
computer. Everything that does is behind a signature (`messages`), except the two messages a phone needs to
become known, which are behind the code on the screen (`pairing`).
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from starlette.types import Receive, Scope, Send

from nexus.phone import messages
from nexus.phone.pairing import Refused
from nexus.phone.parcels import PIECE, Declined, Way
from nexus.phone.speech import LONGEST, RATES
from nexus.security.limits import RateLimiter
from nexus.security.policy import AtTheDesk, Mismatch
from nexus.voice.hearing import VoiceError

if TYPE_CHECKING:
    from nexus.phone.link import PhoneLink

log = logging.getLogger(__name__)
PAGE = Path(__file__).parent / "page"
MAX_BODY = 4096
# An order may be a long message: this many letters, which are up to four bytes each.
MAX_ORDER = 2000
HEARTBEAT = 15.0
# A phone is sent at most one picture in this time. What changes in between comes with the next one.
GATHER = 0.5
STREAMS, STREAMS_EACH = 8, 2
# What makes the picture on a phone change.
_WATCHED = frozenset(
    {
        "machine.vitals",
        "plan.changed",
        "plan.finished",
        "message.added",
        "answer.piece",
        "phase.changed",
        "voice.changed",
        "phone.changed",
        "phone.offered",
    }
)
_KINDS = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}
_FILES = {
    "/": "index.html",
    "/app.js": "app.js",
    "/core.js": "core.js",
    "/ear.js": "ear.js",
    "/talk.js": "talk.js",
    "/app.css": "app.css",
    "/manifest.webmanifest": "manifest.webmanifest",
    "/icon.svg": "icon.svg",
    "/icon-180.png": "icon-180.png",
    "/icon-512.png": "icon-512.png",
}
_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
    "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_ALWAYS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"content-security-policy", _POLICY.encode()),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), geolocation=(), microphone=(self), payment=(), usb=()"),
]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Pair(_Body):
    code: str = Field(min_length=1, max_length=24)
    name: str = Field(default="", max_length=120)
    # 65 bytes in base64 without padding.
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{87}$")


class Wait(_Body):
    waiting: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


_Plan = Annotated[str, StringConstraints(pattern=r"^plan_[0-9a-f]{12}$")]
# The name a phone gives an order or a file. The same name again is the same one, and it counts once.
_KEY = r"[A-Za-z0-9_-]{16,64}"


class Give(_Body):
    order: str = Field(pattern=f"^{_KEY}$")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_ORDER)]


class Answer(_Body):
    plan: _Plan
    step: str = Field(pattern=r"^s[0-9]{1,3}$")
    # The mark of exactly what was on the screen of the phone.
    seal: str = Field(pattern=r"^[0-9a-f]{64}$")
    yes: bool


class Stop(_Body):
    plan: _Plan


class Parcel(_Body):
    file: str = Field(pattern=f"^{_KEY}$")
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0, le=2**50)


class Taken(_Body):
    file: str = Field(pattern=r"^file_[0-9a-f]{12}$")


class _Refusal(Exception):
    def __init__(self, status: int, error: str, **more: Any) -> None:
        super().__init__(error)
        self.status, self.body = status, {"error": error, **more}


# How a file that is not taken or not given is refused.
_DECLINED = {"large": 413, "space": 507, "many": 429, "gone": 410, "order": 422}


def pages() -> tuple[dict[str, tuple[bytes, bytes]], str]:
    """The page, read once, and the mark of this version of it.

    A request never touches a file, so no path can lead out of the folder. The page carries its own mark, and every
    picture carries the mark of the page that belongs to it: after an update of NEXUS a phone loads the new one.
    """
    files = {path: (PAGE / name).read_bytes() for path, name in _FILES.items()}
    mark = hashlib.sha256(b"".join(files.values())).hexdigest()[:12]
    files["/"] = files["/"].replace(b'data-page=""', f'data-page="{mark}"'.encode())
    return {path: (_KINDS[Path(name).suffix].encode(), files[path]) for path, name in _FILES.items()}, mark


class Door:
    """The ASGI application behind the gate."""

    def __init__(
        self,
        link: "PhoneLink",
        came_from: Callable[[int], str | None],
        hosts: frozenset[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._link, self._came_from, self._hosts, self._clock = link, came_from, hosts, clock
        self._pages, self._mark = pages()
        self._calls = RateLimiter(per_second=4, burst=30)
        self._pairings = RateLimiter(per_second=0.5, burst=8)
        self._orders = RateLimiter(per_second=0.5, burst=10)
        # Reading what was said takes the processor a moment.
        self._pauses = RateLimiter(per_second=1, burst=6)
        # A large file is many messages. At home they come as fast as the Wi-Fi carries them.
        self._parts = RateLimiter(per_second=20, burst=60)
        self._streams: dict[str, int] = {}
        self._asks: dict[tuple[str, str], Callable[[Scope, Receive, str], Awaitable[dict[str, Any]]]] = {
            ("POST", "/pair"): self._pair,
            ("POST", "/pair/wait"): self._wait,
            ("GET", "/state"): self._state,
            ("POST", "/order"): self._order,
            ("POST", "/listen"): self._listen,
            ("POST", "/answer"): self._say_yes_or_no,
            ("POST", "/stop"): self._stop,
            ("POST", "/file"): self._file,
            ("POST", "/taken"): self._taken,
            ("POST", "/bye"): self._bye,
        }
        # The few whose path says which file or which order it is about, and which piece of it.
        self._pieces: list[tuple[str, re.Pattern[str], Callable[..., Awaitable[dict[str, Any] | bytes]]]] = [
            ("POST", re.compile(rf"/file/({_KEY})/(0|[1-9]\d{{0,3}})"), self._piece),
            ("GET", re.compile(r"/ready/(file_[0-9a-f]{12})/(0|[1-9]\d{0,3})"), self._ready),
            ("POST", re.compile(rf"/pause/({_KEY})/({'|'.join(map(str, RATES))})"), self._pause),
            ("POST", re.compile(rf"/speak/({_KEY})/({'|'.join(map(str, RATES))})"), self._speak),
            ("GET", re.compile(rf"/sound/({_KEY})/(0|[1-9]\d{{0,2}})"), self._sound),
        ]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        client = scope.get("client")
        address = self._came_from(int(client[1])) if client else None
        try:
            if address is None:
                # Not through the gate: a program on this computer that found the inner port.
                raise _Refusal(403, "outside")
            await self._answer(scope, receive, send, address)
        except _Refusal as refusal:
            await _reply(send, refusal.status, refusal.body)

    async def _answer(self, scope: Scope, receive: Receive, send: Send, address: str) -> None:
        headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
        method, path = str(scope["method"]), str(scope["path"])
        host = headers.get("host", "")
        if host not in self._hosts:
            raise _Refusal(421, "host")
        # A page of another site, open on the phone, must not be able to talk to this computer.
        if headers.get("origin", f"https://{host}") != f"https://{host}":
            raise _Refusal(403, "origin")
        if headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            raise _Refusal(403, "origin")
        found = ((way, asked.fullmatch(path)) for wanted, asked, way in self._pieces if wanted == method)
        way, piece = next((pair for pair in found if pair[1]), (None, None))
        if not (self._parts if piece else self._calls).allow(address):
            raise _Refusal(429, "slow")
        if scope.get("query_string"):
            raise _Refusal(404, "nothing")
        if method == "GET" and path in self._pages:
            kind, body = self._pages[path]
            await _send(send, 200, kind, body, cache=b"no-cache")
        elif (method, path) == ("GET", "/stream"):
            await self._stream(scope, receive, send, address)
        elif (method, path) in self._asks:
            await _reply(send, 200, await self._asks[method, path](scope, receive, address))
        elif way and piece:
            said = await way(scope, receive, address, piece[1], int(piece[2]))
            if isinstance(said, bytes):
                await _send(send, 200, b"application/octet-stream", said)
            else:
                await _reply(send, 200, said)
        else:
            raise _Refusal(404, "nothing")

    # -- becoming known ---------------------------------------------------------------------------

    async def _pair(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        if not self._pairings.allow(address):
            raise _Refusal(429, "slow")
        asked = _parsed(Pair, await _body(scope, receive))
        window = self._link.pairing
        if window is None:
            raise _Refusal(403, "closed")
        try:
            request = window.ask(asked.code, asked.name, messages.decode(asked.key), address)
        except Refused as refused:
            self._link.refused(address, refused.why)
            raise _Refusal(403, refused.why) from refused
        self._link.asked(request)
        return {"door": self._link.door, "computer": self._link.computer, "waiting": request.waiting}

    async def _wait(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        asked = _parsed(Wait, await _body(scope, receive))
        window = self._link.waited(asked.waiting)
        if window is None:
            raise _Refusal(403, "closed")
        window.tick()
        if window.state == "paired":
            return {"state": "paired", "phone": window.phone}
        return {"state": "waiting" if window.state == "asked" else window.state}

    # -- once known -------------------------------------------------------------------------------

    def _known(self, scope: Scope, address: str, body: bytes = b"", may: str | None = "see") -> dict[str, Any]:
        """The phone that signed this message, or a refusal that says as little as it can."""
        try:
            stamp = messages.read(_headers(scope).get("authorization", ""))
            phone = self._link.phones.get(stamp.phone)
            if phone is None:
                raise messages.Unsigned
            said = messages.signed(self._link.door, stamp, str(scope["method"]), str(scope["path"]), body)
            messages.verify(phone["key"], stamp, said)
            messages.fresh(stamp, int(self._clock() * 1000))
        except messages.Unsigned:
            raise _Refusal(401, "unknown") from None
        except messages.Late as late:
            raise _Refusal(409, "clock", now=late.hint) from None
        if not self._link.phones.advance(phone["id"], stamp.number, address):
            again = self._link.phones.get(phone["id"])
            if again is None:
                raise _Refusal(401, "unknown")
            # A copy of a message that already counted, or a phone whose numbers started again.
            raise _Refusal(409, "number", after=again["counter"])
        if may is not None and may not in phone["permissions"]:
            raise _Refusal(403, "permission")
        return phone

    def _picture(self, id: str) -> dict[str, Any]:
        """What this phone may see at this moment. The desk can change that while it watches."""
        phone = self._link.phones.get(id)
        return {"page": self._mark, **self._link.sight(id, frozenset(phone["permissions"] if phone else ()))}

    async def _state(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        return self._picture(str(self._known(scope, address)["id"]))

    async def _order(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        """Hand an order to NEXUS. What becomes of it is in the pictures that follow."""
        body = await _body(scope, receive, 5 * MAX_ORDER)
        phone = self._known(scope, address, body, may="order")
        asked = _parsed(Give, body)
        if not self._orders.allow(str(phone["id"])):
            raise _Refusal(429, "slow")
        try:
            await self._link.orders.give(phone, asked.order, asked.text)
        except Exception:
            log.exception("An order from a phone could not be taken")
            raise _Refusal(500, "failed") from None
        return {"state": "taken"}

    async def _listen(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        """Somebody begins to speak on this phone. Until the order is here, the hearing is read from the disk."""
        self._known(scope, address, await _body(scope, receive), may="order")
        self._link.speech.expect()
        return {"state": "ready"}

    async def _pause(self, scope: Scope, receive: Receive, address: str, order: str, rate: int) -> dict[str, Any]:
        """Whoever speaks into the phone fell silent. They are shown what was heard so far, and the phone is told how long
        the silence has to be before that was the whole sentence."""
        self._expected(scope, "order")
        body = await _body(scope, receive, LONGEST)
        id = str(self._known(scope, address, body, may="order")["id"])
        if not self._pauses.allow(id):
            raise _Refusal(429, "slow")
        try:
            said = await self._link.speech.heard(id, order, body, rate)
        except VoiceError:
            raise _Refusal(503, "deaf") from None
        return {"heard": said.text[:MAX_ORDER], "wait": said.wait}

    async def _speak(self, scope: Scope, receive: Receive, address: str, order: str, rate: int) -> dict[str, Any]:
        """An order that was spoken into the phone. Without a sound, what it said until its last pause was all of it."""
        self._expected(scope, "order")
        body = await _body(scope, receive, LONGEST)
        phone = self._known(scope, address, body, may="order")
        id, speech = str(phone["id"]), self._link.speech
        if not self._orders.allow(id):
            raise _Refusal(429, "slow")
        try:
            said = await speech.heard(id, order, body, rate) if body else speech.last(id, order)
            if said is None or not said.text or said.word == "quiet":
                return {"state": "nothing"}
            if said.word in {"sleep", "away"}:
                # It ends this conversation. The NEXUS at the desk is not sent to sleep with it.
                return {"state": "bye"}
            await self._link.orders.give(phone, order, said.text[:MAX_ORDER], aloud=True)
        except VoiceError:
            raise _Refusal(503, "deaf") from None
        except Exception:
            log.exception("An order that was spoken into a phone could not be taken")
            raise _Refusal(500, "failed") from None
        return {"state": "taken", "heard": said.text[:MAX_ORDER]}

    async def _sound(
        self, scope: Scope, receive: Receive, address: str, order: str, number: int
    ) -> dict[str, Any] | bytes:
        """The next words of the answer to an order that was spoken."""
        phone = self._known(scope, address, may="order")
        try:
            said = await self._link.speech.piece(str(phone["id"]), order, number)
        except VoiceError as error:
            log.warning("An answer could not be read to a phone: %s", error)
            return {"state": "over"}
        return said if isinstance(said, bytes) else {"state": said}

    async def _say_yes_or_no(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        body = await _body(scope, receive)
        phone, answer = self._known(scope, address, body, may="order"), _parsed(Answer, body)
        try:
            self._link.orders.answer(phone, answer.plan, answer.step, answer.seal, answer.yes)
        except AtTheDesk:
            raise _Refusal(403, "desk") from None
        except Mismatch:
            raise _Refusal(410, "late") from None
        return {"state": "heard"}

    async def _stop(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        body = await _body(scope, receive)
        phone = self._known(scope, address, body, may="order")
        stopped = await self._link.orders.stop(phone, _parsed(Stop, body).plan)
        return {"state": "stopped" if stopped else "over"}

    # -- files --------------------------------------------------------------------------------------

    def _expected(self, scope: Scope, may: str) -> None:
        """A look at the envelope before a long message is read: whoever is not known, or may not, sends nothing."""
        try:
            phone = self._link.phones.get(messages.read(_headers(scope).get("authorization", "")).phone)
        except messages.Unsigned:
            phone = None
        if phone is None:
            raise _Refusal(401, "unknown")
        if may not in phone["permissions"]:
            raise _Refusal(403, "permission")

    async def _file(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        """A phone wants to send a file. It is told with which piece to go on."""
        body = await _body(scope, receive)
        phone, file = self._known(scope, address, body, may="files"), _parsed(Parcel, body)
        begin = self._link.parcels.begin
        with _declining():
            return _far(await asyncio.to_thread(begin, str(phone["id"]), file.file, file.name, file.size))

    async def _piece(self, scope: Scope, receive: Receive, address: str, key: str, number: int) -> dict[str, Any]:
        self._expected(scope, "files")
        body = await _body(scope, receive, PIECE)
        phone = self._known(scope, address, body, may="files")
        with _declining():
            way = await asyncio.to_thread(self._link.parcels.take, str(phone["id"]), key, number, body)
        if way.path is not None and way.arrived:
            self._link.came(phone, way.path)
        return _far(way)

    async def _ready(self, scope: Scope, receive: Receive, address: str, id: str, number: int) -> bytes:
        """One piece of a file that a step of a plan has laid ready for this phone."""
        phone = self._known(scope, address, may="files")
        with _declining():
            return await asyncio.to_thread(self._link.parcels.piece, str(phone["id"]), id, number)

    async def _taken(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        """The phone has the file, or does not want it."""
        body = await _body(scope, receive)
        phone = self._known(scope, address, body, may="files")
        self._link.taken(phone, _parsed(Taken, body).file)
        return {"state": "gone"}

    async def _bye(self, scope: Scope, receive: Receive, address: str) -> dict[str, Any]:
        """A phone takes itself off the list. It can remove nobody else."""
        phone = self._known(scope, address, await _body(scope, receive), may=None)
        self._link.remove(str(phone["id"]), by="phone")
        return {"state": "removed"}

    async def _stream(self, scope: Scope, receive: Receive, send: Send, address: str) -> None:
        """The same picture, whole once, and then what changes in it, until the phone goes or is removed."""
        phone = self._known(scope, address)
        id = str(phone["id"])
        if sum(self._streams.values()) >= STREAMS or self._streams.get(id, 0) >= STREAMS_EACH:
            raise _Refusal(429, "busy")
        self._streams[id] = self._streams.get(id, 0) + 1
        removed = self._link.joined(id)
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"application/x-ndjson"),
                        (b"cache-control", b"no-store"),
                        *_ALWAYS,
                    ],
                }
            )

            async def goodbye() -> None:
                while (await receive())["type"] != "http.disconnect":
                    continue

            ways = [
                asyncio.ensure_future(self._tell(send, id)),
                asyncio.ensure_future(goodbye()),
                asyncio.ensure_future(removed.wait()),
            ]
            try:
                await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for way in ways:
                    way.cancel()
                await asyncio.gather(*ways, return_exceptions=True)
            with contextlib.suppress(OSError):
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            self._streams[id] -= 1
            if not self._streams[id]:
                del self._streams[id]
            self._link.left(id, removed)

    async def _tell(self, send: Send, id: str) -> None:
        shown: dict[str, str] = {}
        moment = asyncio.get_running_loop().time
        sent = moment() - HEARTBEAT
        async with self._link.bus.subscribe(watching=True) as queue:
            while True:
                looked = moment()
                parts = {name: _written(part) for name, part in self._picture(id).items()}
                new = [f"{_written(name)}:{part}" for name, part in parts.items() if shown.get(name) != part]
                body = None
                if new:
                    body = "{" + ",".join(new) + "}\n"
                elif looked - sent >= HEARTBEAT:
                    # An empty line says "still here": the phone knows the link is alive, and so does the gate.
                    body = "\n"
                if body is not None:
                    try:
                        await send({"type": "http.response.body", "body": body.encode(), "more_body": True})
                    except OSError:
                        return
                    shown, sent = parts, moment()
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(max(0.2, HEARTBEAT - (moment() - sent))):
                        while (await queue.get()).type not in _WATCHED:
                            continue
                    # The first change after a quiet moment is shown at once. Many of them make one picture.
                    await asyncio.sleep(max(0.05, GATHER - (moment() - looked)))
                    while not queue.empty():
                        queue.get_nowait()


def _far(way: Way) -> dict[str, Any]:
    """The name is said once the file is here, because it may have become another: `photo (2).jpg`."""
    return {"next": way.next, "name": way.path.name} if way.path else {"next": way.next}


@contextlib.contextmanager
def _declining() -> Iterator[None]:
    """What is wrong with a file is said in one word. What is wrong with the disk stays here."""
    try:
        yield
    except Declined as declined:
        raise _Refusal(_DECLINED[declined.why], declined.why) from None
    except OSError:
        log.exception("A file of a phone could not be written or read")
        raise _Refusal(500, "failed") from None


def _written(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _headers(scope: Scope) -> dict[str, str]:
    return {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}


def _parsed[T: BaseModel](model: type[T], body: bytes) -> T:
    try:
        return model.model_validate_json(body)
    except ValidationError:
        raise _Refusal(400, "shape") from None


async def _body(scope: Scope, receive: Receive, most: int = MAX_BODY) -> bytes:
    """What was sent, counted as it arrives: the length a sender claims is not believed."""
    claimed = _headers(scope).get("content-length", "0")
    if not claimed.isdigit() or int(claimed) > most:
        raise _Refusal(413, "large")
    parts, size = [], 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            raise _Refusal(400, "shape")
        size += len(message.get("body", b""))
        if size > most:
            raise _Refusal(413, "large")
        parts.append(message.get("body", b""))
        if not message.get("more_body"):
            return b"".join(parts)


async def _send(send: Send, status: int, kind: bytes, body: bytes, cache: bytes = b"no-store") -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", kind),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", cache),
                *_ALWAYS,
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _reply(send: Send, status: int, body: dict[str, Any]) -> None:
    await _send(send, status, b"application/json", json.dumps(body, separators=(",", ":")).encode())
