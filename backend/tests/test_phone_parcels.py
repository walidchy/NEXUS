"""Files from a phone and files for one: where they land, what they are called, and who may have them."""

import asyncio
import json
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest

from nexus.bootstrap import Nexus
from nexus.phone import link as link_module
from nexus.phone import parcels as parcels_module
from nexus.phone.link import LinkError
from nexus.phone.parcels import MOST, PATIENCE, PIECE, READY, Declined, Parcels, Way, plain_name
from tests.desk import Desk
from tests.fakes import FakeHost, FakePhone
from tests.test_phone_door import Visit
from tests.test_phone_link import Desk as Link

PHONE, OTHER = "phone_0123456789ab", "phone_ba9876543210"
KEY = "a-file-of-the-phone"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def parcels(tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Parcels:
    monkeypatch.setattr(parcels_module, "PIECE", 4)
    return Parcels(tmp_path / "Downloads", clock)


def sent(parcels: Parcels, name: str, content: bytes, key: str = KEY, phone: str = PHONE) -> Path:
    """The whole way of one file, in pieces of four bytes."""
    way = parcels.begin(phone, key, name, len(content))
    while way.path is None:
        way = parcels.take(phone, key, way.next, content[way.next * 4 : way.next * 4 + 4])
    return way.path


# -- its name -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("photo.jpg", "photo.jpg"),
        ("Rapport de Stage (final).pdf", "Rapport de Stage (final).pdf"),
        ("صورة.png", "صورة.png"),
        ("../../../Startup/evil.bat", "evil.bat"),
        ("C:\\Windows\\System32\\drivers\\etc\\hosts", "hosts"),
        ("/etc/passwd", "passwd"),
        ("notes.txt:hidden", "notes.txt_hidden"),
        ("a<b>c|d?.txt", "a_b_c_d_.txt"),
        ("con.txt", "_con.txt"),
        ("NUL", "_NUL"),
        ("name. . ", "name"),
        (".bashrc", "bashrc"),
        ("..", "file"),
        ("", "file"),
        ("photo\u202egpj.exe", "photogpj.exe"),
        ("line\nbreak\x00.txt", "linebreak.txt"),
        ("a" * 300 + ".jpeg", "a" * 100 + ".jpeg"),
    ],
)
def test_a_file_is_called_by_the_last_part_of_what_the_phone_said(said: str, name: str) -> None:
    assert plain_name(said) == name


# -- to this computer -----------------------------------------------------------------------------


def test_a_file_comes_in_pieces_and_is_there_only_when_it_is_whole(parcels: Parcels) -> None:
    assert parcels.begin(PHONE, KEY, "notes.txt", 10) == Way(0)
    assert parcels.take(PHONE, KEY, 0, b"abcd") == Way(1)
    assert parcels.take(PHONE, KEY, 1, b"efgh") == Way(2)
    assert not (parcels.folder / "notes.txt").exists() and parcels.busy(PHONE) and not parcels.busy(OTHER)
    path = parcels.folder / "notes.txt"
    assert parcels.take(PHONE, KEY, 2, b"ij") == Way(3, path, arrived=True)
    assert path.read_bytes() == b"abcdefghij" and [found.name for found in parcels.folder.iterdir()] == ["notes.txt"]
    assert not parcels.busy(PHONE)


def test_nothing_that_is_there_is_replaced(parcels: Parcels) -> None:
    names = [
        sent(parcels, "photo.jpg", content, f"key-number-{content!r}").name for content in (b"one", b"two", b"six")
    ]
    assert names == ["photo.jpg", "photo (2).jpg", "photo (3).jpg"]
    assert (parcels.folder / "photo.jpg").read_bytes() == b"one"


def test_an_empty_file_is_a_file(parcels: Parcels) -> None:
    assert sent(parcels, "empty.txt", b"").read_bytes() == b""


def test_a_phone_that_lost_its_way_goes_on_where_it_was(parcels: Parcels) -> None:
    parcels.begin(PHONE, KEY, "notes.txt", 10)
    parcels.take(PHONE, KEY, 0, b"abcd")
    # The answer was lost, so the same piece comes again. It is not written twice.
    assert parcels.take(PHONE, KEY, 0, b"abcd") == Way(1)
    assert parcels.begin(PHONE, KEY, "notes.txt", 10) == Way(1)
    parcels.take(PHONE, KEY, 1, b"efgh")
    path = parcels.take(PHONE, KEY, 2, b"ij").path
    assert path is not None and path.read_bytes() == b"abcdefghij"
    # So is the last one, whose answer matters most: it is here, and it is not told of a second time.
    assert parcels.take(PHONE, KEY, 2, b"ij") == parcels.begin(PHONE, KEY, "notes.txt", 10) == Way(3, path)
    assert len(list(parcels.folder.iterdir())) == 1


def test_a_piece_that_comes_twice_at_once_is_written_once(parcels: Parcels) -> None:
    content = b"".join(f"{number:04}".encode() for number in range(300))
    parcels.begin(PHONE, KEY, "notes.txt", len(content))
    with ThreadPoolExecutor(8) as crowd:
        for number in range(300):
            piece = content[number * 4 : number * 4 + 4]
            ways = list(crowd.map(parcels.take, [PHONE] * 4, [KEY] * 4, [number] * 4, [piece] * 4))
            assert {way.next for way in ways} == {number + 1}
    assert sum(way.arrived for way in ways) == 1
    assert (parcels.folder / "notes.txt").read_bytes() == content


def test_a_piece_out_of_its_turn_and_more_than_was_said_are_refused(parcels: Parcels) -> None:
    parcels.begin(PHONE, KEY, "notes.txt", 6)
    with pytest.raises(Declined) as declined:
        parcels.take(PHONE, KEY, 1, b"efgh")
    assert declined.value.why == "order"
    parcels.take(PHONE, KEY, 0, b"abcd")
    with pytest.raises(Declined) as declined:
        parcels.take(PHONE, KEY, 1, b"efgh")
    assert declined.value.why == "large" and list(parcels.folder.iterdir()) == []
    with pytest.raises(Declined) as declined:
        parcels.take(PHONE, KEY, 1, b"ef")
    assert declined.value.why == "gone"


def test_too_large_too_many_and_no_room(parcels: Parcels, monkeypatch: pytest.MonkeyPatch) -> None:
    def why(phone: str, key: str, size: int) -> str:
        with pytest.raises(Declined) as declined:
            parcels.begin(phone, key, "film.mp4", size)
        return declined.value.why

    assert why(PHONE, KEY, MOST + 1) == "large"
    for number in range(4):
        parcels.begin(PHONE, f"key-number-{number}", "film.mp4", 10)
    assert why(PHONE, KEY, 10) == "many"
    assert parcels.begin(OTHER, KEY, "film.mp4", 10) == Way(0), "another phone has places of its own"
    monkeypatch.setattr(parcels_module, "_SPARE", 2**60)
    assert why(OTHER, "one-more-of-the-other", 10) == "space"


def test_half_a_file_is_thrown_away_after_a_while(parcels: Parcels, clock: Clock) -> None:
    parcels.begin(PHONE, KEY, "notes.txt", 10)
    clock.now += PATIENCE + 1
    assert not parcels.busy(PHONE)
    parcels.begin(OTHER, KEY, "other.txt", 10)
    assert len(list(parcels.folder.iterdir())) == 1
    with pytest.raises(Declined):
        parcels.take(PHONE, KEY, 0, b"abcd")


def test_a_phone_that_is_removed_leaves_no_halves(parcels: Parcels, tmp_path: Path) -> None:
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"x")
    parcels.begin(PHONE, KEY, "notes.txt", 10)
    parcels.offer(PHONE, file)
    parcels.forget(PHONE)
    assert list(parcels.folder.iterdir()) == [] and parcels.offers(PHONE) == []


# -- to a phone -----------------------------------------------------------------------------------


def test_a_file_lies_ready_for_one_phone_only_and_for_a_while(parcels: Parcels, clock: Clock, tmp_path: Path) -> None:
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"abcdefghij")
    offer = parcels.offer(PHONE, file)
    assert [parcels.piece(PHONE, offer.id, number) for number in range(3)] == [b"abcd", b"efgh", b"ij"]
    for phone, id, number in ((OTHER, offer.id, 0), (PHONE, "file_000000000000", 0), (PHONE, offer.id, 4)):
        with pytest.raises(Declined):
            parcels.piece(phone, id, number)
    clock.now += READY
    assert parcels.offers(PHONE) == []
    with pytest.raises(Declined):
        parcels.piece(PHONE, offer.id, 0)


def test_only_what_was_offered_is_given_and_not_what_the_file_became(parcels: Parcels, tmp_path: Path) -> None:
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"abcdefghij")
    offer = parcels.offer(PHONE, file)
    file.write_bytes(b"something else")
    with pytest.raises(Declined):
        parcels.piece(PHONE, offer.id, 0)
    file.unlink()
    with pytest.raises(Declined):
        parcels.piece(PHONE, offer.id, 0)


def test_the_same_file_lies_ready_once_and_goes_when_the_phone_has_it(parcels: Parcels, tmp_path: Path) -> None:
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"x")
    parcels.offer(PHONE, file)
    offer = parcels.offer(PHONE, file)
    assert parcels.offers(PHONE) == [offer]
    parcels.withdraw(PHONE, offer.id)
    assert parcels.offers(PHONE) == []


# -- through the door -----------------------------------------------------------------------------


@pytest.fixture
async def visit() -> AsyncIterator[Visit]:
    desk = Link()
    desk.picture = {"computer": "DESKTOP-Walid", "said": []}
    await desk.link.turn_on()
    found = Visit(desk)
    yield found
    await found.client.aclose()
    await desk.close()


@pytest.fixture
async def phone(visit: Visit) -> FakePhone:
    found = FakePhone()
    await visit.pair(found, may=("order", "files"))
    return found


async def get(visit: Visit, phone: FakePhone, path: str) -> httpx.Response:
    return await visit.client.get(path, headers=phone.header("GET", path))


async def test_a_phone_sends_a_file_and_the_desk_hears_of_it(visit: Visit, phone: FakePhone) -> None:
    content = b"tea " * 1500
    begun = await visit.send(phone, "/file", {"file": KEY, "name": "../notes.txt", "size": len(content)})
    assert (begun.status_code, begun.json()) == (200, {"next": 0})
    taken = await visit.send(phone, f"/file/{KEY}/0", content)
    assert (taken.status_code, taken.json()) == (200, {"next": 1, "name": "notes.txt"})
    assert (visit.desk.parcels.folder / "notes.txt").read_bytes() == content
    log = visit.desk.audit.read(1)[0]
    assert (log.kind, log.body["file"], log.body["size"]) == ("phone.file", "notes.txt", 6000)
    # The phone did not hear it and asks again: it is told so, and nothing is written a second time.
    again = await visit.send(phone, "/file", {"file": KEY, "name": "../notes.txt", "size": len(content)})
    assert again.json() == {"next": 1, "name": "notes.txt"} and visit.desk.audit.read(1)[0] == log


async def test_who_may_not_send_files_is_stopped_before_the_file_is_read(visit: Visit, phone: FakePhone) -> None:
    await visit.send(phone, "/file", {"file": KEY, "name": "a.txt", "size": 4})
    assert visit.desk.link.allow(phone.id, ["order"])
    path = f"/file/{KEY}/0"

    async def never() -> AsyncIterator[bytes]:
        raise AssertionError("the file was read")
        yield b""

    refused = await visit.client.post(path, content=never(), headers=phone.header("POST", path, b"abcd"))
    assert (refused.status_code, refused.json()) == (403, {"error": "permission"})
    # Somebody who only knows the name of that phone, or no phone at all, gets no further.
    stranger = FakePhone("Somebody else")
    stranger.door, stranger.id = phone.door, phone.id
    refused = await visit.client.post(path, content=never(), headers=stranger.header("POST", path, b"abcd"))
    assert refused.status_code == 403
    refused = await visit.client.post(path, content=never())
    assert (refused.status_code, refused.json()) == (401, {"error": "unknown"})
    begun = await visit.send(phone, "/file", {"file": "another-file-of-it", "name": "a.txt", "size": 4})
    assert begun.status_code == 403


async def test_a_piece_that_was_changed_on_its_way_is_not_written(visit: Visit, phone: FakePhone) -> None:
    await visit.send(phone, "/file", {"file": KEY, "name": "a.txt", "size": 4})
    path = f"/file/{KEY}/0"
    changed = await visit.client.post(path, content=b"abcx", headers=phone.header("POST", path, b"abcd"))
    assert changed.status_code == 401
    # Nor is a piece that was signed for another place.
    moved = await visit.client.post(path, content=b"abcd", headers=phone.header("POST", f"/file/{KEY}/1", b"abcd"))
    assert moved.status_code == 401 and not (visit.desk.parcels.folder / "a.txt").exists()


@pytest.mark.parametrize(
    ("path", "code"),
    [
        (f"/file/{KEY}/00", 404),
        (f"/file/{KEY}/-1", 404),
        (f"/file/{KEY}/0/", 404),
        ("/file/short/0", 404),
        ("/file/..%2f..%2f..%2f..%2fetc/0", 404),
        (f"/file/{KEY}/99999", 404),
        (f"/file/{KEY}/0", 410),
    ],
)
async def test_a_piece_goes_to_a_file_that_was_announced_and_nowhere_else(
    visit: Visit, phone: FakePhone, path: str, code: int
) -> None:
    assert (await visit.send(phone, path, b"abcd")).status_code == code


async def test_what_is_too_large_is_said_and_not_read(visit: Visit, phone: FakePhone) -> None:
    large = await visit.send(phone, "/file", {"file": KEY, "name": "film.mp4", "size": MOST + 1})
    assert (large.status_code, large.json()) == (413, {"error": "large"})
    await visit.send(phone, "/file", {"file": KEY, "name": "film.mp4", "size": MOST})
    assert (await visit.send(phone, f"/file/{KEY}/0", b"x" * (PIECE + 1))).status_code == 413


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"file": KEY, "name": "", "size": 1},
        {"file": KEY, "name": "a", "size": -1},
        {"file": "a/b", "name": "a", "size": 1},
    ],
)
async def test_a_file_of_the_wrong_shape_is_refused(visit: Visit, phone: FakePhone, body: dict[str, Any]) -> None:
    assert (await visit.send(phone, "/file", body)).status_code == 400


async def test_a_phone_takes_what_lies_ready_for_it(visit: Visit, phone: FakePhone, tmp_path: Path) -> None:
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"%PDF " * 1000)
    assert visit.desk.link.hand(file) == "Walid's iPhone"
    offer = visit.desk.parcels.offers(phone.id)[0]
    got = await get(visit, phone, f"/ready/{offer.id}/0")
    assert (got.status_code, got.content) == (200, file.read_bytes())
    assert got.headers["content-type"] == "application/octet-stream" and got.headers["cache-control"] == "no-store"
    assert (await visit.client.get(f"/ready/{offer.id}/0")).status_code == 401
    other = FakePhone("Another phone")
    await visit.pair(other, may=("order", "files"))
    assert (await get(visit, other, f"/ready/{offer.id}/0")).status_code == 410
    assert (await visit.send(phone, "/taken", {"file": offer.id})).json() == {"state": "gone"}
    assert (await get(visit, phone, f"/ready/{offer.id}/0")).status_code == 410


# -- at the desk ----------------------------------------------------------------------------------


async def test_files_that_come_together_are_told_of_once(
    visit: Visit, phone: FakePhone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link_module, "_TOGETHER", 0.05)
    for number, name in enumerate(("a.jpg", "b.jpg")):
        key = f"file-number-{number}-of-it"
        await visit.send(phone, "/file", {"file": key, "name": name, "size": 1})
        await visit.send(phone, f"/file/{key}/0", b"x")
    assert visit.desk.orders.came == []
    await asyncio.sleep(0.15)
    assert visit.desk.orders.came == [("Walid's iPhone", ["a.jpg", "b.jpg"])]


async def test_a_file_is_handed_to_the_phone_that_may_have_it(visit: Visit, phone: FakePhone, tmp_path: Path) -> None:
    link, file = visit.desk.link, tmp_path / "cv.pdf"
    file.write_bytes(b"x")
    old = FakePhone("Old iPad")
    await visit.pair(old, may=("order",))
    assert [row["name"] for row in link.takers()] == ["Walid's iPhone"]
    with pytest.raises(LinkError, match="may not take files"):
        link.hand(file, id=old.id)
    assert link.allow(old.id, ["order", "files"])
    with pytest.raises(LinkError, match=r"Say for which phone it is: Walid's iPhone or Old iPad\."):
        link.hand(file)
    assert (link.hand(file, "ipad"), link.hand(file, id=phone.id)) == ("Old iPad", "Walid's iPhone")
    assert link.allow(old.id, []) and link.allow(phone.id, [])
    with pytest.raises(LinkError, match="No phone may take files"):
        link.hand(file)


def paired(nexus: Nexus, name: str = "Walid's iPhone", *may: str) -> dict[str, Any]:
    key = f"{nexus.phone.phones.count():a>87}"
    return nexus.phone.phones.add(name, key, ["see", "order", *may])


async def test_what_came_from_a_phone_is_what_the_next_order_is_about(nexus: Nexus, host: FakeHost, home: Path) -> None:
    phone = paired(nexus, "Walid's iPhone", "files")
    file = home / "Downloads" / "NEXUS" / "report.pdf"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"x")
    nexus.phone.orders.received(phone, [file])
    chat = nexus.phone.orders.thread(phone["id"])
    assert chat is not None
    lines = nexus.conversations.messages(chat)
    assert [(line["role"], line["text"], line["channel"]) for line in lines] == [
        ("user", "report.pdf", "phone"),
        ("nexus", "report.pdf is here, in Downloads/NEXUS.", "typed"),
    ]
    await nexus.phone.orders.give(phone, "order-open-it-0001", "open it")
    await nexus.operator.wait()
    assert host.opened == [str(file)]


async def test_a_model_hands_a_file_to_the_phone_that_asked(desk: Desk) -> None:
    nexus = desk.nexus
    cv = desk.home / "Documents" / "cv.pdf"
    cv.write_bytes(b"%PDF")
    paired(nexus, "Old iPad", "files")
    phone = paired(nexus, "Walid's iPhone", "files")
    desk.plays([("phone.send", {"path": "Documents/cv.pdf"})], "It is on your phone.")
    await nexus.phone.orders.give(phone, "order-send-cv-0001", "could you get me my cv over here?")
    await nexus.operator.wait()
    (offer,) = nexus.phone.parcels.offers(phone["id"])
    assert offer.path == cv
    may = frozenset({"see", "order", "files"})
    assert nexus.phone.sight(phone["id"], may)["ready"] == [{"id": offer.id, "name": "cv.pdf", "size": 4}]
    assert "ready" not in nexus.phone.sight(phone["id"], may - {"files"})
    assert str(desk.home) not in json.dumps(nexus.phone.sight(phone["id"], may)["ready"])


async def test_a_file_that_holds_keys_goes_to_no_phone(desk: Desk) -> None:
    nexus = desk.nexus
    phone = paired(nexus, "Walid's iPhone", "files")
    (desk.home / ".ssh").mkdir()
    (desk.home / ".ssh" / "id_rsa").write_text("secret")
    desk.plays([("phone.send", {"path": ".ssh/id_rsa"})], "I may not give you that.")
    await nexus.phone.orders.give(phone, "order-send-key-001", "could you get me my ssh key over here?")
    await nexus.operator.wait()
    assert nexus.phone.parcels.offers(phone["id"]) == []


async def test_a_model_hears_of_the_phone_only_when_there_is_one(desk: Desk) -> None:
    def offered() -> bool:
        return any(tool["name"].replace("_", ".") == "phone.send" for tool in desk.nexus.agent.offers())

    assert not offered()
    paired(desk.nexus, "Walid's iPhone")
    assert not offered()
    paired(desk.nexus, "Walid's iPhone", "files")
    assert offered()
