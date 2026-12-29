"""Phone Link over a real network card: real connections, real TLS, the real server behind the real gate.

These need an address of a private network on the machine that runs them, because nothing else is ever
listened on. Where there is none, they are skipped, and say so.
"""

import asyncio
import hashlib
import json
import re
import secrets
import socket
import ssl
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from nexus.phone.link import Listening, listen
from nexus.phone.network import Card, Network
from nexus.phone.parcels import PIECE
from tests.fakes import FakeNetwork, FakePhone
from tests.test_phone_link import Desk

CARDS = Network().cards()
pytestmark = pytest.mark.skipif(not CARDS, reason="This machine has no address of a private network")


def free_pair(address: str) -> int:
    """A port that is free on this address together with the one after it."""
    for _ in range(50):
        with socket.socket() as first:
            first.bind((address, 0))
            port = int(first.getsockname()[1])
            with socket.socket() as second:
                try:
                    second.bind((address, port + 1))
                except OSError:
                    continue
                return port
    raise AssertionError("No two free ports in a row")


class Home:
    """NEXUS at home, with Phone Link turned on, on the card this machine really has."""

    def __init__(self) -> None:
        self.card: Card = CARDS[0]
        self.desk = Desk(self.card)
        self.desk.network = FakeNetwork(self.card)
        self.desk.listen = listen  # type: ignore[assignment]
        self.desk.picture = {"computer": "DESKTOP-Walid", "voice": "sleeping", "said": []}
        self.link = self.desk.link = self.desk.start()
        self.link._kept.port = free_pair(self.card.address)
        self.url = f"https://{self.card.address}:{self.link._kept.port}"

    async def certificate(self) -> bytes:
        """What a phone does first: fetch the certificate from the page that offers it, in the clear."""
        view = await self.link.open_welcome()
        assert view.welcome is not None
        async with httpx.AsyncClient(trust_env=False) as plain:
            page = await plain.get(view.welcome.page)
            assert page.status_code == 200
            file = re.search(r'href="([^"]+\.crt)"', page.text)
            assert file is not None
            found = await plain.get(f"http://{self.card.address}:{self.link._kept.port + 1}{file[1]}")
            assert found.status_code == 200
            return found.content

    async def phone(self) -> httpx.AsyncClient:
        """A browser on a phone that was told to trust this computer."""
        trusted = ssl.create_default_context(cadata=await self.certificate())
        return httpx.AsyncClient(verify=trusted, base_url=self.url, timeout=10, trust_env=False)

    async def pair(self, client: httpx.AsyncClient, phone: FakePhone) -> None:
        self.link.open_pairing()
        assert self.link.pairing is not None
        body = {"code": self.link.pairing.shown, "name": phone.name, "key": phone.key}
        asked = await client.post("/pair", json=body)
        assert asked.status_code == 200, asked.text
        phone.door = asked.json()["door"]
        self.link.answer(True)
        answer = await client.post("/pair/wait", json={"waiting": asked.json()["waiting"]})
        phone.id = answer.json()["phone"]


@pytest.fixture
async def home() -> AsyncIterator[Home]:
    found = Home()
    await found.link.turn_on()
    assert found.link.view.state == "on", found.link.view
    yield found
    await found.desk.close()


async def test_a_phone_that_trusts_the_computer_reaches_the_page_over_https(home: Home) -> None:
    async with await home.phone() as client:
        page = await client.get("/")
        assert page.status_code == 200 and "<title>NEXUS</title>" in page.text
        assert page.http_version == "HTTP/1.1"
        assert "server" not in page.headers
        stream = page.extensions["network_stream"]
        assert stream.get_extra_info("ssl_object").version() in {"TLSv1.3", "TLSv1.2"}


async def test_the_certificate_a_phone_fetches_has_the_fingerprint_on_the_screen(home: Home) -> None:
    fetched = await home.certificate()
    assert hashlib.sha256(fetched).hexdigest().upper() == home.link.view.fingerprint


async def test_a_phone_that_was_not_told_to_trust_it_refuses_the_connection(home: Home) -> None:
    async with httpx.AsyncClient(base_url=home.url, trust_env=False) as stranger:
        with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):
            await stranger.get("/")


async def test_the_door_does_not_answer_in_the_clear(home: Home) -> None:
    async with httpx.AsyncClient(trust_env=False) as plain:
        with pytest.raises(httpx.HTTPError):
            await plain.get(home.url.replace("https://", "http://"))


async def test_from_pairing_to_the_live_picture_and_to_removal(home: Home) -> None:
    phone = FakePhone()
    async with await home.phone() as client:
        await home.pair(client, phone)
        state = await client.get("/state", headers=phone.header("GET", "/state"))
        assert {"computer": "DESKTOP-Walid", "voice": "sleeping", "orders": False}.items() <= state.json().items()
        row = home.link.phones.all()[0]
        assert row["address"] == home.card.address  # where the phone really was, not 127.0.0.1

        async with client.stream("GET", "/stream", headers=phone.header("GET", "/stream")) as answer:
            assert answer.status_code == 200
            lines = answer.aiter_lines()
            assert json.loads(await anext(lines))["voice"] == "sleeping"
            assert home.link.view.phones[0].connected
            home.desk.picture = {"computer": "DESKTOP-Walid", "voice": "speaking", "said": []}
            home.desk.bus.publish("voice.changed", {})
            async with asyncio.timeout(5):
                assert json.loads(await anext(lines))["voice"] == "speaking"
            # Removed at the desk: the picture ends, and the next message is a stranger's.
            home.link.remove(phone.id)
            async with asyncio.timeout(5):
                assert [line async for line in lines] == []
        gone = await client.get("/state", headers=phone.header("GET", "/state"))
        assert (gone.status_code, gone.json()) == (401, {"error": "unknown"})


async def test_an_order_of_two_thousand_letters_arrives_whole_and_the_answer_comes_back(home: Home) -> None:
    phone = FakePhone()
    async with await home.phone() as client:
        await home.pair(client, phone)
        assert home.link.allow(phone.id, ["order"])
        body = json.dumps({"order": "k3J9x_-0Qw8eRt5y", "text": "ش" * 2000}, ensure_ascii=False).encode()
        taken = await client.post("/order", content=body, headers=phone.header("POST", "/order", body))
        assert (taken.status_code, taken.json()) == (200, {"state": "taken"})
        assert home.desk.orders.given == [("Walid's iPhone", "k3J9x_-0Qw8eRt5y", "ش" * 2000)]
        # The desk takes the right back, and the next order is refused.
        assert home.link.allow(phone.id, [])
        refused = await client.post("/order", content=body, headers=phone.header("POST", "/order", body))
        assert (refused.status_code, refused.json()) == (403, {"error": "permission"})


async def test_a_file_of_nine_megabytes_goes_there_and_back(home: Home, tmp_path: Path) -> None:
    phone, key, content = FakePhone(), "a-film-of-the-phone", secrets.token_bytes(9 * 1024**2 + 5)
    async with await home.phone() as client:
        await home.pair(client, phone)
        assert home.link.allow(phone.id, ["order", "files"])
        body = json.dumps({"file": key, "name": "film.mp4", "size": len(content)}).encode()
        way = (await client.post("/file", content=body, headers=phone.header("POST", "/file", body))).json()
        while "name" not in way:
            path, piece = f"/file/{key}/{way['next']}", content[way["next"] * PIECE :][:PIECE]
            taken = await client.post(path, content=piece, headers=phone.header("POST", path, piece))
            assert taken.status_code == 200, taken.text
            way = taken.json()
        assert way == {"next": 3, "name": "film.mp4"}
        assert (home.desk.parcels.folder / "film.mp4").read_bytes() == content

        (tmp_path / "back.mp4").write_bytes(content)
        home.link.hand(tmp_path / "back.mp4")
        offer = home.desk.parcels.offers(phone.id)[0]
        paths = [f"/ready/{offer.id}/{number}" for number in range(3)]
        back = [(await client.get(path, headers=phone.header("GET", path))).content for path in paths]
        assert b"".join(back) == content


async def test_a_phone_that_goes_away_is_noticed(home: Home) -> None:
    phone = FakePhone()
    client = await home.phone()
    await home.pair(client, phone)
    async with client.stream("GET", "/stream", headers=phone.header("GET", "/stream")) as answer:
        await anext(answer.aiter_lines())
        assert home.link.view.phones[0].connected
    await client.aclose()
    async with asyncio.timeout(5):
        while home.link.view.phones[0].connected:
            await asyncio.sleep(0.02)


async def test_turning_it_off_closes_the_port_and_what_was_open(home: Home) -> None:
    phone = FakePhone()
    async with await home.phone() as client:
        await home.pair(client, phone)
        async with client.stream("GET", "/stream", headers=phone.header("GET", "/stream")) as answer:
            lines = answer.aiter_lines()
            await anext(lines)
            await home.link.turn_off()
            with pytest.raises((httpx.HTTPError, StopAsyncIteration)):
                async with asyncio.timeout(5):
                    await anext(lines)
        with pytest.raises(httpx.ConnectError):
            await client.get("/")
    for port in (home.link._kept.port, home.link._kept.port + 1):
        with socket.socket() as probe:
            probe.settimeout(2)
            assert probe.connect_ex((home.card.address, port)) != 0


async def test_a_header_that_claims_another_origin_is_not_believed(home: Home) -> None:
    """The server sits behind the gate, like behind a proxy. It must not trust what a proxy would say."""
    home.link.open_pairing()
    lying = {"x-forwarded-for": "10.9.9.9", "forwarded": "for=10.9.9.9;proto=http", "x-forwarded-proto": "http"}
    async with await home.phone() as client:
        body = {"code": "WRONG000", "name": "x", "key": FakePhone().key}
        assert (await client.post("/pair", json=body, headers=lying)).json() == {"error": "wrong"}
    assert home.desk.audit.read(1)[0].body == {"address": home.card.address}


async def test_the_server_behind_the_gate_refuses_whoever_did_not_come_through_it(home: Home) -> None:
    """A program on this computer can find the inner port. It is told nothing there, not even the page."""
    door = home.link._door
    assert isinstance(door, Listening)
    inner = door.server.servers[0].sockets[0].getsockname()
    assert inner[0] == "127.0.0.1"
    unchecked = ssl.create_default_context()
    unchecked.check_hostname, unchecked.verify_mode = False, ssl.CERT_NONE
    async with httpx.AsyncClient(verify=unchecked, trust_env=False) as local:
        answer = await local.get(f"https://127.0.0.1:{inner[1]}/", headers={"host": home.url.removeprefix("https://")})
    assert (answer.status_code, answer.json()) == (403, {"error": "outside"})


async def test_the_certificate_page_knows_two_addresses_and_closes_with_the_window(home: Home) -> None:
    view = await home.link.open_welcome()
    assert view.welcome is not None
    base = f"http://{home.card.address}:{home.link._kept.port + 1}"
    async with httpx.AsyncClient(trust_env=False) as plain:
        page = await plain.get(view.welcome.page)
        assert "Let this phone trust DESKTOP-Walid" in page.text
        assert "script" not in page.text.lower() and home.link.view.fingerprint not in page.text
        file = re.search(r'href="([^"]+)"', page.text)
        assert file is not None
        certificate = await plain.get(base + file[1])
        assert certificate.headers["content-type"] == "application/x-x509-ca-cert"
        for wrong in ("/", "/x", view.welcome.page.removeprefix(base) + "x", file[1] + "x", "/NEXUS-DESKTOP-Walid.crt"):
            assert (await plain.get(base + wrong)).status_code == 404
        assert (await plain.post(view.welcome.page)).status_code == 404
        await home.link.close_welcome()
        with pytest.raises(httpx.ConnectError):
            await plain.get(view.welcome.page)


async def test_two_starts_do_not_show_the_same_key(home: Home) -> None:
    async def shown() -> bytes:
        async with await home.phone() as client:
            answer = await client.get("/icon.svg")
            return bytes(answer.extensions["network_stream"].get_extra_info("ssl_object").getpeercert(True))

    first = await shown()
    await home.link.turn_off()
    await home.link.turn_on()
    assert await shown() != first
