"""What makes a message from a phone count.

Every message is signed with the key that phone made when it was paired, a key that cannot be copied out of the
phone. The signature covers what is asked, the moment, and a number that only goes up, so a message that was
copied on its way is worth nothing a second time, and nothing at all a few minutes later.
"""

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from nexus.phone.pairing import point

SCHEME = "NEXUS-PHONE"
# How far the clock of a phone may be from the clock of this computer, in milliseconds.
WINDOW = 120_000
_FIELDS = re.compile(r"(phone_[0-9a-f]{12})\.(\d{1,16})\.(\d{1,16})\.([A-Za-z0-9_-]{86})")


class Unsigned(Exception):
    """Not a message from a phone this computer knows. The phone is told nothing more than that."""


class Late(Exception):
    """Signed by a known phone, and still not counted: its clock is off, or its number did not go up."""

    def __init__(self, why: Literal["clock", "number"], hint: int) -> None:
        super().__init__(why)
        self.why, self.hint = why, hint


@dataclass(frozen=True)
class Stamp:
    """What a phone writes on a message, beside the message itself."""

    phone: str
    at: int
    number: int
    signature: bytes


def encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def decode(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as error:
        raise ValueError("Not base64.") from error


def read(header: str) -> Stamp:
    """`Authorization: NEXUS-PHONE <phone>.<milliseconds>.<number>.<signature>`"""
    scheme, _, rest = header.partition(" ")
    found = _FIELDS.fullmatch(rest.strip()) if scheme == SCHEME else None
    if found is None:
        raise Unsigned
    return Stamp(found[1], int(found[2]), int(found[3]), decode(found[4]))


def signed(door: str, stamp: Stamp, method: str, path: str, body: bytes) -> bytes:
    """The exact bytes a phone signs. The page builds the same lines."""
    lines = (
        "NEXUS-PHONE-1",
        door,
        stamp.phone,
        method.upper(),
        path,
        str(stamp.at),
        str(stamp.number),
        encode(hashlib.sha256(body).digest()),
    )
    return "\n".join(lines).encode()


def verify(key: str, stamp: Stamp, message: bytes) -> None:
    """Raises unless the phone with this key signed exactly this."""
    raw = stamp.signature
    if len(raw) != 64:
        raise Unsigned
    # WebCrypto writes the two numbers of a signature one after the other. The library wants them wrapped.
    wrapped = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    try:
        point(decode(key)).verify(wrapped, message, ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError) as error:
        raise Unsigned from error


def fresh(stamp: Stamp, now: int) -> None:
    """Raises when the moment written on a message is not now."""
    if abs(now - stamp.at) > WINDOW:
        raise Late("clock", now)
