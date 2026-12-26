"""Signed messages: what a phone signs, and what does not count."""

import hashlib

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from nexus.phone.messages import WINDOW, Late, Stamp, Unsigned, decode, encode, fresh, read, signed, verify

NOW = 1_800_000_000_000


class Phone:
    """What the page does with WebCrypto, done here with the same numbers."""

    def __init__(self, id: str = "phone_0123456789ab") -> None:
        self.id = id
        self._key = ec.generate_private_key(ec.SECP256R1())
        self.key = encode(
            self._key.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
        )

    def sign(self, message: bytes) -> bytes:
        r, s = decode_dss_signature(self._key.sign(message, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")

    def header(self, door: str, method: str, path: str, body: bytes = b"", at: int = NOW, number: int = 1) -> str:
        blank = Stamp(self.id, at, number, b"")
        return f"NEXUS-PHONE {self.id}.{at}.{number}.{encode(self.sign(signed(door, blank, method, path, body)))}"


@pytest.fixture(scope="module")
def phone() -> Phone:
    return Phone()


def test_a_message_signed_by_the_phone_counts(phone: Phone) -> None:
    stamp = read(phone.header("door_1", "GET", "/state"))
    assert (stamp.phone, stamp.at, stamp.number) == (phone.id, NOW, 1)
    verify(phone.key, stamp, signed("door_1", stamp, "GET", "/state", b""))
    fresh(stamp, NOW + 5_000)


def test_the_signed_lines_are_these_and_no_others(phone: Phone) -> None:
    """The page builds the same text. A change here has to be made there too."""
    stamp = Stamp("phone_0123456789ab", 1700000000000, 7, b"")
    digest = encode(hashlib.sha256(b'{"a":1}').digest())
    assert signed("door_1", stamp, "post", "/pair", b'{"a":1}') == (
        f"NEXUS-PHONE-1\ndoor_1\nphone_0123456789ab\nPOST\n/pair\n1700000000000\n7\n{digest}".encode()
    )


@pytest.mark.parametrize(
    "change",
    [
        {"door": "door_2"},
        {"method": "POST"},
        {"path": "/stream"},
        {"body": b"x"},
        {"at": NOW + 1},
        {"number": 2},
    ],
)
def test_anything_changed_after_signing_is_noticed(phone: Phone, change: dict[str, object]) -> None:
    stamp = read(phone.header("door_1", "GET", "/state"))
    said = {"door": "door_1", "method": "GET", "path": "/state", "body": b"", **change}
    altered = Stamp(stamp.phone, int(said.pop("at", stamp.at)), int(said.pop("number", stamp.number)), stamp.signature)  # type: ignore[call-overload]
    with pytest.raises(Unsigned):
        verify(
            phone.key, altered, signed(str(said["door"]), altered, str(said["method"]), str(said["path"]), said["body"])
        )  # type: ignore[arg-type]


def test_the_signature_of_another_phone_does_not_count(phone: Phone) -> None:
    other = Phone()
    stamp = read(other.header("door_1", "GET", "/state"))
    with pytest.raises(Unsigned):
        verify(phone.key, stamp, signed("door_1", stamp, "GET", "/state", b""))


@pytest.mark.parametrize(
    "header",
    [
        "",
        "Bearer abc",
        "NEXUS-PHONE",
        "NEXUS-PHONE phone_0123456789ab.1.1.short",
        "NEXUS-PHONE phone_0123456789ab.1.1." + "A" * 87,
        "NEXUS-PHONE phone_XYZ.1.1." + "A" * 86,
        "NEXUS-PHONE phone_0123456789ab.-1.1." + "A" * 86,
        "NEXUS-PHONE phone_0123456789ab.1.1." + "A" * 86 + " extra",
        "nexus-phone phone_0123456789ab.1.1." + "A" * 86,
        "NEXUS-PHONE phone_0123456789ab." + "9" * 17 + ".1." + "A" * 86,
    ],
)
def test_a_header_that_is_not_exactly_the_expected_shape_is_not_read(header: str) -> None:
    with pytest.raises(Unsigned):
        read(header)


def test_a_signature_of_the_right_shape_and_the_wrong_content_is_refused(phone: Phone) -> None:
    stamp = read("NEXUS-PHONE phone_0123456789ab.1.1." + "A" * 86)
    with pytest.raises(Unsigned):
        verify(phone.key, stamp, b"anything")
    with pytest.raises(Unsigned):
        verify("not-a-key", stamp, b"anything")


@pytest.mark.parametrize("off", [-WINDOW - 1, WINDOW + 1, 86_400_000])
def test_a_message_from_another_moment_is_late(phone: Phone, off: int) -> None:
    stamp = read(phone.header("door_1", "GET", "/state", at=NOW + off))
    with pytest.raises(Late) as late:
        fresh(stamp, NOW)
    assert (late.value.why, late.value.hint) == ("clock", NOW)


@pytest.mark.parametrize("off", [-WINDOW, 0, WINDOW])
def test_a_clock_that_is_a_little_off_is_fine(phone: Phone, off: int) -> None:
    fresh(read(phone.header("door_1", "GET", "/state", at=NOW + off)), NOW)


def test_base64_without_padding_both_ways() -> None:
    for size in range(0, 70):
        data = bytes(range(size))
        assert decode(encode(data)) == data and "=" not in encode(data)
    with pytest.raises(ValueError, match="Not base64"):
        decode("a")
