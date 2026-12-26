"""The door, as a phone meets it: a short list of messages, and a refusal for everything else."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from nexus.phone import door as door_module
from nexus.phone.pairing import digits
from tests.fakes import FakePhone
from tests.test_phone_link import Desk

HOST = "192.168.1.20:8722"


class Visit:
    """A phone on the home network, talking to the door through a browser."""

    def __init__(self, desk: Desk) -> None:
        self.desk = desk
        self.app = desk.listen.door.app
        self.gate = desk.listen.door.gate
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, client=("127.0.0.1", 40001)), base_url=f"https://{HOST}"
        )

    async def pair(self, phone: FakePhone, yes: bool = True) -> httpx.Response:
        """What the page does, step by step, with the click at the desk in the middle."""
        link = self.desk.link
        link.open_pairing()
        assert link.pairing is not None
        asked = await self.client.post("/pair", json={"code": link.pairing.shown, "name": phone.name, "key": phone.key})
        assert asked.status_code == 200, asked.text
        phone.door = asked.json()["door"]
        waiting = {"waiting": asked.json()["waiting"]}
        assert (await self.client.post("/pair/wait", json=waiting)).json() == {"state": "waiting"}
        link.answer(yes)
        answer = await self.client.post("/pair/wait", json=waiting)
        if yes:
            phone.id = answer.json()["phone"]
        return answer


@pytest.fixture
async def visit() -> AsyncIterator[Visit]:
    desk = Desk()
    desk.picture = {"computer": "DESKTOP-Walid", "voice": "sleeping", "said": []}
    await desk.link.turn_on()
    found = Visit(desk)
    yield found
    await found.client.aclose()
    await desk.link.close()
    desk.database.close()


@pytest.fixture
async def phone(visit: Visit) -> FakePhone:
    found = FakePhone()
    assert (await visit.pair(found)).json()["state"] == "paired"
    return found


# -- the page -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("/", "text/html; charset=utf-8"),
        ("/app.js", "text/javascript; charset=utf-8"),
        ("/app.css", "text/css; charset=utf-8"),
        ("/manifest.webmanifest", "application/manifest+json"),
        ("/icon.svg", "image/svg+xml"),
        ("/icon-180.png", "image/png"),
        ("/icon-512.png", "image/png"),
    ],
)
async def test_the_page_is_served_with_strict_headers(visit: Visit, path: str, kind: str) -> None:
    answer = await visit.client.get(path)
    assert answer.status_code == 200 and answer.headers["content-type"] == kind
    assert len(answer.content) > 100
    policy = answer.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "script-src 'self'" in policy and "unsafe" not in policy
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["referrer-policy"] == "no-referrer"
    assert answer.headers["cache-control"] == "no-cache"
    assert "server" not in answer.headers or "uvicorn" not in answer.headers["server"]


async def test_the_page_says_nothing_about_the_computer_or_its_user(visit: Visit) -> None:
    for path in ("/", "/app.js", "/app.css", "/manifest.webmanifest"):
        body = (await visit.client.get(path)).text
        assert "DESKTOP-Walid" not in body and visit.desk.link.door not in body


async def test_the_page_has_no_code_in_it_that_the_policy_would_have_to_allow(visit: Visit) -> None:
    page = (await visit.client.get("/")).text
    assert '<script src="/app.js" defer></script>' in page
    assert page.count("<script") == 1 and "onclick" not in page and "style=" not in page and "<style" not in page
    script = (await visit.client.get("/app.js")).text
    assert "innerHTML" not in script and "eval(" not in script and "document.write" not in script
    assert "extractable: false" in script or ", false, ['sign']" in script


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/state"),
        ("GET", "/index.html"),
        ("GET", "/../secrets"),
        ("GET", "/%2e%2e/nexus.sqlite3"),
        ("GET", "/app.js/"),
        ("GET", "/pair"),
        ("POST", "/"),
        ("PUT", "/state"),
        ("DELETE", "/state"),
        ("OPTIONS", "/state"),
        ("HEAD", "/"),
        ("POST", "/orders"),
        ("GET", "/health"),
        ("GET", "/docs"),
    ],
)
async def test_what_is_not_on_the_list_does_not_exist(visit: Visit, method: str, path: str) -> None:
    answer = await visit.client.request(method, path)
    assert answer.status_code == 404
    assert answer.content in {b'{"error":"nothing"}', b""}


async def test_a_question_mark_in_the_address_finds_nothing(visit: Visit) -> None:
    assert (await visit.client.get("/?next=/state")).status_code == 404
    assert (await visit.client.get("/state?phone=phone_0123456789ab")).status_code == 404


@pytest.mark.parametrize(
    "host", ["evil.example", "192.168.1.20", "192.168.1.20:8723", "192.168.1.21:8722", "localhost:8722", ""]
)
async def test_another_host_name_is_refused(visit: Visit, host: str) -> None:
    """A page on the web that points its own name at this computer gets nothing, not even the page."""
    assert (await visit.client.get("/", headers={"host": host})).status_code == 421


async def test_the_local_name_of_the_computer_is_accepted(visit: Visit) -> None:
    assert (await visit.client.get("/", headers={"host": "desktop-walid.local:8722"})).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "null"},
        {"origin": f"http://{HOST}"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
async def test_a_page_of_another_site_cannot_talk_to_the_door(visit: Visit, headers: dict[str, str]) -> None:
    visit.desk.link.open_pairing()
    answer = await visit.client.post("/pair", json={"code": "x", "name": "x", "key": "A" * 87}, headers=headers)
    assert answer.status_code == 403 and answer.json() == {"error": "origin"}
    assert visit.desk.link.pairing is not None and visit.desk.link.pairing.tries == 5


async def test_a_program_on_this_computer_that_found_the_inner_port_is_refused(visit: Visit) -> None:
    visit.gate.origin = None  # the gate did not pass this connection on
    answer = await visit.client.get("/")
    assert (answer.status_code, answer.json()) == (403, {"error": "outside"})


async def test_a_header_cannot_change_where_a_message_came_from(visit: Visit) -> None:
    visit.desk.link.open_pairing()
    lying = {"x-forwarded-for": "10.9.9.9", "forwarded": "for=10.9.9.9", "x-real-ip": "10.9.9.9"}
    await visit.client.post("/pair", json={"code": "WRONG000", "name": "x", "key": FakePhone().key}, headers=lying)
    assert visit.desk.audit.read(1)[0].body == {"address": "192.168.1.50"}


# -- becoming known -------------------------------------------------------------------------------


async def test_a_phone_is_paired_by_the_code_and_the_desk(visit: Visit) -> None:
    phone = FakePhone()
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    code = link.pairing.code
    asked = await visit.client.post("/pair", json={"code": link.pairing.shown, "name": phone.name, "key": phone.key})
    assert asked.status_code == 200
    said = asked.json()
    assert set(said) == {"door", "computer", "waiting"} and said["computer"] == "DESKTOP-Walid"
    # Both screens show the same six digits, each worked out on its own side.
    shown = link.view.pairing
    assert shown is not None and shown.request is not None
    assert shown.request.digits == digits(code, said["door"], phone.raw)
    assert link.phones.all() == []
    link.answer(True)
    answer = (await visit.client.post("/pair/wait", json={"waiting": said["waiting"]})).json()
    assert answer["state"] == "paired" and answer["phone"] == link.phones.all()[0]["id"]


async def test_a_refusal_at_the_desk_reaches_the_phone(visit: Visit) -> None:
    assert (await visit.pair(FakePhone("A stranger"), yes=False)).json() == {"state": "refused"}
    assert visit.desk.link.phones.all() == []


async def test_without_an_open_code_nothing_can_be_asked(visit: Visit) -> None:
    answer = await visit.client.post("/pair", json={"code": "ABCD-EFGH", "name": "x", "key": FakePhone().key})
    assert (answer.status_code, answer.json()) == (403, {"error": "closed"})


async def test_a_wrong_code_is_refused_and_five_of_them_close_the_code(visit: Visit) -> None:
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    for _ in range(5):
        answer = await visit.client.post("/pair", json={"code": "WRONG000", "name": "x", "key": FakePhone().key})
        assert (answer.status_code, answer.json()) == (403, {"error": "wrong"})
    right = await visit.client.post("/pair", json={"code": link.pairing.shown, "name": "x", "key": FakePhone().key})
    assert (right.status_code, right.json()) == (403, {"error": "closed"})
    assert visit.desk.kinds().count("phone.pairing.wrong_code") == 5


async def test_the_code_counts_once(visit: Visit) -> None:
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    body = {"code": link.pairing.shown, "name": "First", "key": FakePhone().key}
    assert (await visit.client.post("/pair", json=body)).status_code == 200
    second = await visit.client.post("/pair", json={**body, "name": "Second", "key": FakePhone().key})
    assert (second.status_code, second.json()) == (403, {"error": "used"})


async def test_the_answer_waits_for_the_phone_even_when_the_desk_has_moved_on(visit: Visit) -> None:
    """Somebody says yes and closes the page at once. The phone asks a second later, and has to hear the yes."""
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    phone = FakePhone()
    asked = await visit.client.post("/pair", json={"code": link.pairing.shown, "name": phone.name, "key": phone.key})
    waiting = {"waiting": asked.json()["waiting"]}
    link.answer(True)
    link.close_pairing()
    link.open_pairing()  # and already adds the next phone
    answer = (await visit.client.post("/pair/wait", json=waiting)).json()
    assert answer == {"state": "paired", "phone": link.phones.all()[0]["id"]}
    # A refusal is heard too, and the new code is not touched by any of it.
    stranger = await visit.client.post("/pair", json={"code": link.pairing.shown, "name": "x", "key": FakePhone().key})
    link.answer(False)
    link.close_pairing()
    assert (await visit.client.post("/pair/wait", json={"waiting": stranger.json()["waiting"]})).json() == {
        "state": "refused"
    }
    assert (await visit.client.post("/pair/wait", json=waiting)).json()["state"] == "paired"


async def test_an_answer_is_not_kept_for_ever(visit: Visit) -> None:
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    window = link.pairing
    asked = await visit.client.post("/pair", json={"code": window.shown, "name": "x", "key": FakePhone().key})
    link.answer(True)
    link.close_pairing()
    window.until = 0  # two minutes later
    await link._settle()
    late = await visit.client.post("/pair/wait", json={"waiting": asked.json()["waiting"]})
    assert (late.status_code, late.json()) == (403, {"error": "closed"})


async def test_only_the_phone_that_asked_hears_the_answer(visit: Visit) -> None:
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    await visit.client.post("/pair", json={"code": link.pairing.shown, "name": "First", "key": FakePhone().key})
    link.answer(True)
    guess = await visit.client.post("/pair/wait", json={"waiting": "A" * 32})
    assert (guess.status_code, guess.json()) == (403, {"error": "closed"})


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"[]",
        b'{"code": "ABCD-EFGH"}',
        b'{"code": "ABCD-EFGH", "name": "x", "key": "short"}',
        b'{"code": "ABCD-EFGH", "name": "x", "key": "' + b"A" * 87 + b'", "admin": true}',
        b'{"code": "' + b"A" * 30 + b'", "name": "x", "key": "' + b"A" * 87 + b'"}',
        b'{"code": 12345678, "name": "x", "key": "' + b"A" * 87 + b'"}',
    ],
)
async def test_a_message_of_the_wrong_shape_is_refused_whole(visit: Visit, body: bytes) -> None:
    visit.desk.link.open_pairing()
    answer = await visit.client.post("/pair", content=body, headers={"content-type": "application/json"})
    assert (answer.status_code, answer.json()) == (400, {"error": "shape"})
    assert visit.desk.link.pairing is not None and visit.desk.link.pairing.tries == 5


async def test_something_that_is_not_a_key_is_refused(visit: Visit) -> None:
    link = visit.desk.link
    link.open_pairing()
    assert link.pairing is not None
    answer = await visit.client.post("/pair", json={"code": link.pairing.shown, "name": "x", "key": "A" * 87})
    assert (answer.status_code, answer.json()) == (403, {"error": "key"})


async def test_a_message_that_is_too_large_is_not_read(visit: Visit) -> None:
    visit.desk.link.open_pairing()
    large = await visit.client.post("/pair", content=b"x" * 5000, headers={"content-type": "application/json"})
    assert (large.status_code, large.json()) == (413, {"error": "large"})

    async def pieces() -> AsyncIterator[bytes]:
        for _ in range(60):
            yield b"x" * 100

    # A sender that does not say how much is coming is counted as it arrives.
    unsaid = await visit.client.post("/pair", content=pieces())
    assert (unsaid.status_code, unsaid.json()) == (413, {"error": "large"})


async def test_guessing_codes_fast_is_slowed_down(visit: Visit) -> None:
    visit.desk.link.open_pairing()
    seen = []
    for _ in range(12):
        answer = await visit.client.post("/pair", json={"code": "ABCD-EFGH", "name": "x", "key": "bad"})
        seen.append(answer.status_code)
    assert 429 in seen and seen[:8] == [400] * 8


async def test_too_many_messages_from_one_address_are_slowed_down(visit: Visit) -> None:
    seen = [(await visit.client.get("/icon.svg")).status_code for _ in range(40)]
    assert seen[:30] == [200] * 30 and 429 in seen
    # Another phone is not slowed down by it.
    visit.gate.origin = "192.168.1.51"
    assert (await visit.client.get("/icon.svg")).status_code == 200


# -- once known -----------------------------------------------------------------------------------


async def test_a_paired_phone_sees_the_state(visit: Visit, phone: FakePhone) -> None:
    answer = await visit.client.get("/state", headers=phone.header("GET", "/state"))
    assert answer.status_code == 200
    assert answer.json() == {"computer": "DESKTOP-Walid", "voice": "sleeping", "said": []}
    assert answer.headers["cache-control"] == "no-store"
    row = visit.desk.link.phones.all()[0]
    assert row["address"] == "192.168.1.50" and row["seen_at"] is not None and row["counter"] == phone.number


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"authorization": "Bearer something"},
        {"authorization": "NEXUS-PHONE phone_ffffffffffff.1.1." + "A" * 86},
    ],
)
async def test_without_a_signature_of_a_known_phone_nothing_is_shown(
    visit: Visit, phone: FakePhone, headers: dict[str, str]
) -> None:
    answer = await visit.client.get("/state", headers=headers)
    assert (answer.status_code, answer.json()) == (401, {"error": "unknown"})


async def test_a_signature_for_another_message_door_or_phone_does_not_count(visit: Visit, phone: FakePhone) -> None:
    for wrong in (
        phone.header("GET", "/stream"),
        phone.header("POST", "/state"),
        phone.header("GET", "/state", door="door_0000000000000000"),
        phone.header("GET", "/state", b"something"),
        FakePhone().header("GET", "/state"),
    ):
        answer = await visit.client.get("/state", headers=wrong)
        assert (answer.status_code, answer.json()) == (401, {"error": "unknown"})


async def test_a_copy_of_a_message_counts_once(visit: Visit, phone: FakePhone) -> None:
    """Replay: somebody who recorded a message sends it again."""
    signed = phone.header("GET", "/state")
    assert (await visit.client.get("/state", headers=signed)).status_code == 200
    again = await visit.client.get("/state", headers=signed)
    assert (again.status_code, again.json()) == (409, {"error": "number", "after": phone.number})
    older = phone.header("GET", "/state", number=phone.number - 5)
    assert (await visit.client.get("/state", headers=older)).status_code == 409
    assert (await visit.client.get("/state", headers=phone.header("GET", "/state"))).status_code == 200


async def test_two_copies_that_arrive_together_do_not_both_count(visit: Visit, phone: FakePhone) -> None:
    signed = phone.header("GET", "/state")
    answers = await asyncio.gather(*(visit.client.get("/state", headers=signed) for _ in range(6)))
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409, 409, 409, 409]


@pytest.mark.parametrize("off", [-130_000, 130_000, -86_400_000])
async def test_a_message_from_another_moment_is_refused_and_told_the_time(
    visit: Visit, phone: FakePhone, off: int
) -> None:
    now = int(time.time() * 1000)
    answer = await visit.client.get("/state", headers=phone.header("GET", "/state", at=now + off, number=now + 10**6))
    assert answer.status_code == 409 and answer.json()["error"] == "clock"
    assert abs(answer.json()["now"] - now) < 5000
    # It did not use up a number: the phone sets its clock right and is heard.
    assert visit.desk.link.phones.all()[0]["counter"] < now + 10**6


async def test_a_removed_phone_is_a_stranger_at_once(visit: Visit, phone: FakePhone) -> None:
    assert visit.desk.link.remove(phone.id)
    answer = await visit.client.get("/state", headers=phone.header("GET", "/state"))
    assert (answer.status_code, answer.json()) == (401, {"error": "unknown"})


async def test_a_new_certificate_makes_every_phone_a_stranger(visit: Visit, phone: FakePhone) -> None:
    await visit.desk.link.renew()
    again = Visit(visit.desk)
    answer = await again.client.get("/state", headers=phone.header("GET", "/state"))
    assert (answer.status_code, answer.json()) == (401, {"error": "unknown"})
    await again.client.aclose()


async def test_a_phone_can_take_itself_off_the_list_and_nobody_else(visit: Visit, phone: FakePhone) -> None:
    other = FakePhone("Another phone")
    await visit.pair(other)
    answer = await visit.client.post("/bye", content=b"{}", headers=phone.header("POST", "/bye", b"{}"))
    assert (answer.status_code, answer.json()) == (200, {"state": "removed"})
    assert [row["name"] for row in visit.desk.link.phones.all()] == ["Another phone"]
    assert visit.desk.audit.read(1)[0].body["by"] == "phone"
    assert (await visit.client.get("/state", headers=phone.header("GET", "/state"))).status_code == 401
    assert (await visit.client.get("/state", headers=other.header("GET", "/state"))).status_code == 200


async def test_a_phone_that_may_not_see_is_shown_nothing(visit: Visit, phone: FakePhone) -> None:
    from sqlalchemy import update

    from nexus.infrastructure.database.tables import Phone

    with visit.desk.database.session() as session:
        session.execute(update(Phone).values(permissions=[]))
    answer = await visit.client.get("/state", headers=phone.header("GET", "/state"))
    assert (answer.status_code, answer.json()) == (403, {"error": "permission"})


# -- the picture that stays open --------------------------------------------------------------------


class Watching:
    """A phone that keeps `/stream` open. Lines arrive as the door sends them."""

    def __init__(self, visit: Visit, phone: FakePhone, headers: dict[str, str] | None = None) -> None:
        self.lines: asyncio.Queue[bytes] = asyncio.Queue()
        self.status = 0
        self.headers: dict[str, str] = {}
        self._leave: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        signed = headers if headers is not None else phone.header("GET", "/stream")
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/stream",
            "query_string": b"",
            "client": ("127.0.0.1", 40002),
            "headers": [(b"host", HOST.encode()), *((k.encode(), v.encode()) for k, v in signed.items())],
        }
        self.task = asyncio.create_task(visit.app(scope, self._leave.get, self._send))

    async def _send(self, message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
            self.headers = {key.decode(): value.decode() for key, value in message["headers"]}
        else:
            await self.lines.put(message.get("body", b""))

    async def line(self, wait: float = 3.0) -> bytes:
        async with asyncio.timeout(wait):
            return await self.lines.get()

    async def leave(self) -> None:
        await self._leave.put({"type": "http.disconnect"})
        async with asyncio.timeout(3):
            await self.task


@pytest.fixture(autouse=True)
def _quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(door_module, "GATHER", 0.02)


async def test_the_picture_arrives_at_once_and_again_when_it_changes(visit: Visit, phone: FakePhone) -> None:
    watching = Watching(visit, phone)
    assert json.loads(await watching.line()) == {"computer": "DESKTOP-Walid", "voice": "sleeping", "said": []}
    assert watching.status == 200 and watching.headers["content-type"] == "application/x-ndjson"
    assert visit.desk.link.view.phones[0].connected
    visit.desk.picture = {"computer": "DESKTOP-Walid", "voice": "listening", "said": []}
    visit.desk.bus.publish("voice.changed", {})
    assert json.loads(await watching.line())["voice"] == "listening"
    await watching.leave()
    assert not visit.desk.link.view.phones[0].connected


async def test_what_did_not_change_is_not_sent_again(visit: Visit, phone: FakePhone) -> None:
    watching = Watching(visit, phone)
    await watching.line()
    for _ in range(5):
        visit.desk.bus.publish("machine.vitals", {})
        await asyncio.sleep(0.05)
    assert watching.lines.empty()
    # What a phone has no business with does not even wake the door.
    visit.desk.picture = {"computer": "DESKTOP-Walid", "voice": "speaking", "said": []}
    visit.desk.bus.publish("settings.changed", {})
    await asyncio.sleep(0.1)
    assert watching.lines.empty()
    await watching.leave()


async def test_an_empty_line_says_that_the_computer_is_still_there(
    visit: Visit, phone: FakePhone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(door_module, "HEARTBEAT", 0.2)
    watching = Watching(visit, phone)
    await watching.line()
    assert await watching.line() == b"\n"
    assert await watching.line() == b"\n"
    await watching.leave()


async def test_removing_the_phone_ends_what_it_was_watching(visit: Visit, phone: FakePhone) -> None:
    watching = Watching(visit, phone)
    await watching.line()
    visit.desk.link.remove(phone.id)
    assert await watching.line() == b""  # the answer is ended
    async with asyncio.timeout(3):
        await watching.task
    assert visit.desk.link.view.phones == []


async def test_turning_the_door_off_ends_it_too(visit: Visit, phone: FakePhone) -> None:
    watching = Watching(visit, phone)
    await watching.line()
    await visit.desk.link.turn_off()
    async with asyncio.timeout(3):
        await watching.task


async def test_a_stranger_cannot_watch(visit: Visit, phone: FakePhone) -> None:
    watching = Watching(visit, phone, headers={})
    async with asyncio.timeout(3):
        await watching.task
    assert watching.status == 401 and json.loads(await watching.line()) == {"error": "unknown"}
    assert not visit.desk.link.view.phones[0].connected


async def test_one_phone_cannot_hold_many_pictures_open(visit: Visit, phone: FakePhone) -> None:
    kept = [Watching(visit, phone) for _ in range(door_module.STREAMS_EACH)]
    for watching in kept:
        await watching.line()
    extra = Watching(visit, phone)
    async with asyncio.timeout(3):
        await extra.task
    assert extra.status == 429 and json.loads(await extra.line()) == {"error": "busy"}
    for watching in kept:
        await watching.leave()
    assert not visit.desk.link.view.phones[0].connected
    again = Watching(visit, phone)
    assert (await again.line()).startswith(b"{")
    await again.leave()


async def test_a_new_line_in_the_conversation_is_read_again(visit: Visit, phone: FakePhone) -> None:
    forgotten = []
    visit.desk.link.said = lambda: forgotten.append(1)
    watching = Watching(visit, phone)
    await watching.line()
    before = len(forgotten)
    visit.desk.picture = {"computer": "DESKTOP-Walid", "voice": "sleeping", "said": [{"by": "nexus", "text": "Done."}]}
    visit.desk.bus.publish("message.added", {})
    assert json.loads(await watching.line())["said"] == [{"by": "nexus", "text": "Done."}]
    assert len(forgotten) > before
    await watching.leave()
