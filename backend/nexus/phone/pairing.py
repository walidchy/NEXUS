"""How a phone becomes known: a code read from the screen of the computer, and a yes at the desk.

The code is on the screen for two minutes and counts once. It says that the phone is in the room. It does not
say whose phone it is, so nothing is paired until somebody at the computer has compared six digits that both
screens show and said yes.
"""

import hashlib
import hmac
import re
import secrets
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from cryptography.hazmat.primitives.asymmetric import ec

# Letters and digits that are not mistaken for each other when read from a screen: no I, L, O or U.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LIFETIME = 120.0
TRIES = 5
_LOOKALIKE = str.maketrans({"O": "0", "I": "1", "L": "1"})
State = Literal["open", "asked", "paired", "refused", "closed"]


class Refused(Exception):
    """A phone asked for something this window does not give. `why` is one word the page knows."""

    def __init__(self, why: Literal["closed", "wrong", "used", "key"]) -> None:
        super().__init__(why)
        self.why = why


def clean_code(typed: str) -> str:
    """What somebody typed, as the code it stands for: spaces and dashes are for the eye only."""
    return re.sub(r"[\s-]+", "", typed).upper().translate(_LOOKALIKE)


def clean_name(given: str) -> str:
    """The name a phone gives itself, safe to show: one line of ordinary characters."""
    kept = "".join(" " if unicodedata.category(letter)[0] in "CZ" else letter for letter in given)
    return " ".join(kept.split())[:40] or "Phone"


def point(key: bytes) -> ec.EllipticCurvePublicKey:
    """The public half of a phone's key, as WebCrypto exports it: 65 bytes, a point on P-256."""
    if len(key) != 65 or key[0] != 4:
        raise ValueError("Not an uncompressed point.")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)


def digits(code: str, door: str, key: bytes) -> str:
    """Six digits that both screens can work out on their own. They differ when the keys differ."""
    said = hmac.new(clean_code(code).encode(), b"NEXUS pairing\n" + door.encode() + b"\n" + key, hashlib.sha256)
    number = int.from_bytes(said.digest()[:4], "big") % 1_000_000
    return f"{number:06d}"


@dataclass(frozen=True)
class Request:
    """A phone that gave the right code, and waits for the answer of the desk."""

    name: str
    key: bytes
    address: str
    digits: str
    # What the phone shows to hear how it went. Only that phone has it.
    waiting: str


@dataclass
class Pairing:
    """One window for adding one phone. It lives in memory, and ends with the service."""

    door: str
    clock: Callable[[], float] = time.monotonic
    code: str = field(default_factory=lambda: "".join(secrets.choice(ALPHABET) for _ in range(8)))
    tries: int = TRIES
    state: State = "open"
    request: Request | None = None
    phone: str | None = None
    until: float = 0.0

    def __post_init__(self) -> None:
        self.until = self.clock() + LIFETIME

    @property
    def left(self) -> float:
        return max(0.0, self.until - self.clock())

    @property
    def shown(self) -> str:
        """The code as it is read aloud or typed: two groups of four."""
        return f"{self.code[:4]}-{self.code[4:]}"

    def tick(self) -> bool:
        """Close what has waited too long. True when that changed something."""
        if self.state in {"open", "asked"} and self.left <= 0:
            self.state, self.request = "closed", None
            return True
        return False

    def ask(self, code: str, name: str, key: bytes, address: str) -> Request:
        """A phone gives the code and its key. From here on only the desk can go further."""
        self.tick()
        if self.state == "asked" or (self.state in {"paired", "refused"}):
            raise Refused("used")
        if self.state != "open":
            raise Refused("closed")
        if not secrets.compare_digest(clean_code(code).encode(), self.code.encode()):
            self.tries -= 1
            if self.tries <= 0:
                self.state = "closed"
            raise Refused("wrong")
        try:
            point(key)
        except ValueError as error:
            raise Refused("key") from error
        self.request = Request(
            clean_name(name), key, address, digits(self.code, self.door, key), secrets.token_urlsafe(24)
        )
        # The desk has as long to answer as the phone had to ask.
        self.state, self.until = "asked", self.clock() + LIFETIME
        return self.request

    def answer(self, yes: bool, phone: str | None = None) -> Request | None:
        """The answer of the desk. Returns the request it answered, or nothing when there was none any more."""
        self.tick()
        if self.state != "asked" or self.request is None:
            return None
        self.state, self.phone = ("paired", phone) if yes else ("refused", None)
        # The phone asks every second how it went. The answer waits for it, whatever the desk does next.
        self.until = self.clock() + LIFETIME
        return self.request

    def waits(self, token: str) -> bool:
        """Whether this is the phone that asked."""
        return self.request is not None and secrets.compare_digest(token.encode(), self.request.waiting.encode())
