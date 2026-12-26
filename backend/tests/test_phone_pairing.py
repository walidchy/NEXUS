"""Pairing: the code counts once and for two minutes, and nothing is paired without the desk."""

import hashlib
import hmac

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from nexus.phone.pairing import ALPHABET, LIFETIME, Pairing, Refused, clean_code, clean_name, digits, point


def phone_key() -> bytes:
    """What `crypto.subtle.exportKey('raw', publicKey)` gives on a phone."""
    return (
        ec.generate_private_key(ec.SECP256R1())
        .public_key()
        .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )


class Clock:
    def __init__(self) -> None:
        self.at = 1000.0

    def __call__(self) -> float:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def window(clock: Clock) -> Pairing:
    return Pairing("door_1", clock)


def test_the_code_is_eight_characters_that_are_easy_to_read(window: Pairing) -> None:
    assert len(window.code) == 8 and set(window.code) <= set(ALPHABET)
    assert window.shown == f"{window.code[:4]}-{window.code[4:]}"
    assert not set("ILOU") & set(ALPHABET)
    assert len({Pairing("d").code for _ in range(200)}) == 200


def test_the_right_code_and_a_key_wait_for_the_desk(window: Pairing) -> None:
    key = phone_key()
    request = window.ask(window.code, "Walid's iPhone", key, "192.168.1.50")
    assert window.state == "asked"
    assert (request.name, request.address, request.key) == ("Walid's iPhone", "192.168.1.50", key)
    assert request.digits == digits(window.code, "door_1", key) and len(request.digits) == 6
    assert window.phone is None  # nothing is paired yet


def test_typed_with_spaces_dashes_small_letters_and_lookalikes(window: Pairing) -> None:
    window.code = "0AB1C2DE"
    typed = "oab-i c2 de"
    assert clean_code(typed) == "0AB1C2DE"
    assert window.ask(typed, "Phone", phone_key(), "10.0.0.2").name == "Phone"


def test_it_counts_once(window: Pairing) -> None:
    window.ask(window.code, "First", phone_key(), "192.168.1.50")
    with pytest.raises(Refused, match="used"):
        window.ask(window.code, "Second", phone_key(), "192.168.1.66")
    assert window.request is not None and window.request.name == "First"


def test_it_ends_after_two_minutes(window: Pairing, clock: Clock) -> None:
    clock.at += LIFETIME - 1
    assert window.left == pytest.approx(1.0)
    clock.at += 1.5
    with pytest.raises(Refused, match="closed"):
        window.ask(window.code, "Late", phone_key(), "192.168.1.50")
    assert window.state == "closed"


def test_five_wrong_codes_close_it_even_for_the_right_one(window: Pairing) -> None:
    for left in (4, 3, 2, 1):
        with pytest.raises(Refused, match="wrong"):
            window.ask("AAAAAAAA", "Guess", phone_key(), "192.168.1.66")
        assert (window.tries, window.state) == (left, "open")
    with pytest.raises(Refused, match="wrong"):
        window.ask("AAAAAAAA", "Guess", phone_key(), "192.168.1.66")
    assert window.state == "closed"
    with pytest.raises(Refused, match="closed"):
        window.ask(window.code, "Owner", phone_key(), "192.168.1.50")


@pytest.mark.parametrize("key", [b"", b"\x04" + b"\x00" * 64, b"\x02" + b"\x01" * 32, b"\x04" + b"\x01" * 63])
def test_something_that_is_not_a_key_is_refused_and_costs_no_try(window: Pairing, key: bytes) -> None:
    with pytest.raises(Refused, match="key"):
        window.ask(window.code, "Phone", key, "192.168.1.50")
    assert (window.state, window.tries) == ("open", 5)


def test_only_the_desk_pairs(window: Pairing) -> None:
    request = window.ask(window.code, "Walid's iPhone", phone_key(), "192.168.1.50")
    assert window.answer(True, "phone_1") is request
    assert (window.state, window.phone) == ("paired", "phone_1")
    assert window.answer(True, "phone_2") is None  # one answer


def test_the_desk_can_say_no(window: Pairing) -> None:
    window.ask(window.code, "A stranger", phone_key(), "192.168.1.66")
    assert window.answer(False) is not None
    assert (window.state, window.phone) == ("refused", None)
    with pytest.raises(Refused, match="used"):
        window.ask(window.code, "A stranger", phone_key(), "192.168.1.66")


def test_a_question_nobody_answers_ends_too(window: Pairing, clock: Clock) -> None:
    window.ask(window.code, "Phone", phone_key(), "192.168.1.50")
    clock.at += LIFETIME - 1
    assert not window.tick()
    clock.at += 2
    assert window.tick() and window.state == "closed" and window.request is None
    assert window.answer(True, "phone_1") is None


def test_only_the_phone_that_asked_hears_the_answer(window: Pairing) -> None:
    assert not window.waits("anything")
    request = window.ask(window.code, "Phone", phone_key(), "192.168.1.50")
    assert window.waits(request.waiting)
    assert not window.waits(request.waiting + "x") and not window.waits("")


# -- the six digits ---------------------------------------------------------------------------


def test_the_digits_are_what_a_phone_works_out_on_its_own() -> None:
    """The page computes them with WebCrypto: HMAC-SHA-256 keyed with the code, over these exact bytes."""
    key = phone_key()
    said = hmac.new(b"0AB1C2DE", b"NEXUS pairing\ndoor_1\n" + key, hashlib.sha256).digest()
    assert digits("0ab1-c2de", "door_1", key) == f"{int.from_bytes(said[:4], 'big') % 1_000_000:06d}"


def test_another_key_another_code_or_another_door_gives_other_digits() -> None:
    key = phone_key()
    seen = {
        digits("0AB1C2DE", "door_1", key),
        digits("0AB1C2DE", "door_1", phone_key()),
        digits("0AB1C2DF", "door_1", key),
        digits("0AB1C2DE", "door_2", key),
    }
    assert len(seen) == 4


# -- what a phone says about itself -----------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Walid's iPhone", "Walid's iPhone"),
        ("  iPhone \n de\tWalid  ", "iPhone de Walid"),
        ("", "Phone"),
        ("\x00\x1b[31m", "[31m"),
        ("x" * 90, "x" * 40),
        ("هاتف وليد", "هاتف وليد"),
        ("a\u202eb", "a b"),
    ],
)
def test_the_name_is_one_line_of_ordinary_characters(given: str, shown: str) -> None:
    assert clean_name(given) == shown


def test_a_point_is_checked_to_be_on_the_curve() -> None:
    assert isinstance(point(phone_key()), ec.EllipticCurvePublicKey)
    with pytest.raises(ValueError, match="Invalid EC key"):
        point(b"\x04" + b"\x05" * 64)
