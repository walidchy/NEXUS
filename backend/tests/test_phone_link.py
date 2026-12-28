"""Phone Link, as the desk sees it: off until it is turned on, open at home only, and every change written down."""

import asyncio
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from nexus.application.bus import Bus
from nexus.infrastructure.database import Database
from nexus.infrastructure.database.repositories import Notifications, Phones, SettingsTable
from nexus.phone.identity import Identity
from nexus.phone.link import PHONES, LinkError, May, PhoneLink
from nexus.phone.parcels import Parcels
from nexus.phone.speech import Said
from nexus.security.audit import AuditTrail
from nexus.security.secrets import SecretStore
from tests.fakes import HOME, OFFICE, FakeListen, FakeNetwork, FakePhone


class NoOrders:
    """Stands where NEXUS takes orders from, and only writes down what would have been asked of it."""

    def __init__(self) -> None:
        self.given: list[tuple[str, str, str]] = []
        self.answers: list[tuple[str, str, str, str, bool]] = []
        self.stopped: list[tuple[str, str]] = []
        self.came: list[tuple[str, list[str]]] = []
        self.problem: Exception | None = None

    async def give(self, phone: dict[str, Any], order: str, text: str, aloud: bool = False) -> None:
        self.given.append((phone["name"], order, text))
        if self.problem:
            raise self.problem

    def answer(self, phone: dict[str, Any], plan: str, step: str, seal: str, yes: bool) -> None:
        self.answers.append((phone["name"], plan, step, seal, yes))
        if self.problem:
            raise self.problem

    async def stop(self, phone: dict[str, Any], plan: str) -> bool:
        self.stopped.append((phone["name"], plan))
        return True

    def received(self, phone: dict[str, Any], files: list[Path]) -> None:
        self.came.append((phone["name"], [file.name for file in files]))


class NoSpeech:
    """Hears what a test has decided that it hears."""

    def __init__(self) -> None:
        self.hears, self.expected = True, 0
        self.said = Said("open the report", None, 1.2)
        self.sounds: list[tuple[str, str, int, int]] = []
        self.parts: list[bytes] = []
        self.problem: Exception | None = None

    def expect(self) -> None:
        self.expected += 1

    async def heard(self, phone: str, order: str, sound: bytes, rate: int) -> Said:
        self.sounds.append((phone, order, len(sound), rate))
        if self.problem:
            raise self.problem
        return self.said

    def last(self, phone: str, order: str) -> Said | None:
        return self.said if any(known[:2] == (phone, order) for known in self.sounds) else None

    async def piece(self, phone: str, order: str, number: int) -> bytes | str:
        return self.parts[number] if number < len(self.parts) else "over"


class Desk:
    """Everything a link needs, with nothing of a real computer in it."""

    def __init__(self, *cards: Any, routers: dict[str, str] | None = None) -> None:
        self.database = Database(None)
        self.bus, self.secrets, self.audit = Bus(), SecretStore(), AuditTrail(self.database)
        self.network = FakeNetwork(*(cards or (HOME,)), routers=routers)
        self.listen = FakeListen()
        self.picture: dict[str, Any] = {"computer": "desk", "said": []}
        self.orders = NoOrders()
        self._folder = tempfile.TemporaryDirectory(prefix="nexus-phone-")
        self.parcels = Parcels(Path(self._folder.name) / "Downloads")
        self.speech = NoSpeech()
        self.tray: list[tuple[bool, int]] = []
        self.link = self.start()

    def start(self) -> PhoneLink:
        """A start of NEXUS: what was written stays, what was in memory is gone."""
        return PhoneLink(
            SettingsTable(self.database),
            Phones(self.database),
            self.secrets,
            self.bus,
            self.audit,
            Notifications(self.database),
            lambda _phone, may: {**self.picture, "orders": "order" in may},
            self.orders,  # type: ignore[arg-type]
            self.parcels,
            self.speech,  # type: ignore[arg-type]
            network=self.network,
            computer="DESKTOP-Walid",
            listen=self.listen,
            tray=lambda open, watching: self.tray.append((open, watching)),
        )

    async def close(self) -> None:
        await self.link.close()
        self.database.close()
        self._folder.cleanup()

    def kinds(self) -> list[str]:
        return [entry.kind for entry in reversed(self.audit.read(100))]

    def pair(self, phone: FakePhone, link: PhoneLink | None = None, may: tuple[May, ...] = ()) -> str:
        """The whole of pairing, with the click at the desk."""
        link = link or self.link
        link.open_pairing()
        assert link.pairing is not None
        link.asked(link.pairing.ask(link.pairing.code, phone.name, phone.raw, "192.168.1.50"))
        link.answer(True, may)
        phone.id, phone.door = str(link.pairing.phone), link.door
        return phone.id


@pytest.fixture
async def desk() -> AsyncIterator[Desk]:
    found = Desk()
    yield found
    await found.close()


# -- off, on, and off again -----------------------------------------------------------------------


async def test_a_new_nexus_listens_to_nothing(desk: Desk) -> None:
    view = desk.link.view
    assert (view.enabled, view.state, view.address, view.fingerprint) == (False, "off", None, None)
    await desk.link._settle()
    assert desk.listen.opened == [] and desk.kinds() == []
    with pytest.raises(LinkError, match="Turn Phone Link on first"):
        desk.link.open_pairing()
    with pytest.raises(LinkError, match="Turn Phone Link on first"):
        await desk.link.open_welcome()


async def test_turned_on_it_listens_at_the_address_of_the_home_network(desk: Desk) -> None:
    view = await desk.link.turn_on()
    assert (view.enabled, view.state, view.address, view.port, view.card) == (True, "on", "192.168.1.20", 8722, "Wi-Fi")
    assert view.exact and view.problem == ""
    assert view.fingerprint is not None and len(view.fingerprint) == 64
    door = desk.listen.door
    assert (door.address, door.port) == ("192.168.1.20", 8722)
    assert door.context is not None  # it speaks HTTPS, and nothing else
    assert desk.kinds() == ["phone.certificate", "phone.on"]


async def test_turned_off_everything_closes_and_the_phones_stay_paired(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.pair(FakePhone())
    await desk.link.open_welcome()
    desk.link.open_pairing()
    door, welcome = desk.listen.door, desk.listen.welcome
    view = await desk.link.turn_off()
    assert (view.enabled, view.state, view.address, view.pairing, view.welcome) == (False, "off", None, None, None)
    assert not door.alive and not welcome.alive
    assert [phone.name for phone in view.phones] == ["Walid's iPhone"]
    assert desk.kinds()[-1] == "phone.off"


async def test_it_comes_back_after_a_restart_with_the_same_certificate(desk: Desk) -> None:
    first = await desk.link.turn_on()
    await desk.link.close()
    again = desk.start()
    assert again.view.state == "off" and again.view.enabled  # nothing listens before the first look
    await again._settle()
    assert (again.view.state, again.view.fingerprint) == ("on", first.fingerprint)
    await again.close()


async def test_what_is_kept_in_the_database_cannot_sign(desk: Desk) -> None:
    await desk.link.turn_on()
    kept = SettingsTable(desk.database).get("phone")
    assert kept is not None and "PRIVATE" not in str(kept)
    secret = desk.secrets.get("phone_authority")
    assert secret and secret not in str(kept)
    Identity.restore(kept["identity"], secret)


# -- the network it was turned on for -------------------------------------------------------------


async def test_on_another_network_it_stays_closed(desk: Desk) -> None:
    """A laptop that goes to a café: same kind of addresses, another router."""
    await desk.link.turn_on()
    door = desk.listen.door
    desk.network.routers = {"Wi-Fi": "de:ad:be:ef:00:99"}
    await desk.link._settle()
    view = desk.link.view
    assert (view.state, view.address, view.enabled) == ("elsewhere", None, True)
    assert "another network" in view.problem and not door.alive
    # Back home, it opens again by itself.
    desk.network.routers = {"Wi-Fi": "aa:bb:cc:00:00:01"}
    await desk.link._settle()
    assert desk.link.view.state == "on" and desk.listen.door is not door


async def test_the_user_can_open_it_on_the_new_network_and_then_that_is_home(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.network.found, desk.network.routers = [OFFICE], {"Ethernet": "11:22:33:44:55:66"}
    await desk.link._settle()
    assert desk.link.view.state == "elsewhere"
    view = await desk.link.turn_on()
    assert (view.state, view.address, view.card) == ("on", "10.4.0.7", "Ethernet")


async def test_a_new_address_on_the_same_network_moves_the_door(desk: Desk) -> None:
    await desk.link.turn_on()
    first = desk.listen.door
    desk.network.found = [type(HOME)("Wi-Fi", "192.168.1.77", "192.168.1.0/24")]
    await desk.link._settle()
    assert desk.link.view.address == "192.168.1.77" and not first.alive
    assert desk.listen.door.address == "192.168.1.77"


async def test_without_a_network_nothing_listens(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.network.found = []
    await desk.link._settle()
    assert (desk.link.view.state, desk.link.view.address) == ("no_network", None)


async def test_it_cannot_be_turned_on_without_a_private_network() -> None:
    desk = Desk()
    desk.network.found = []
    with pytest.raises(LinkError, match="not on a home or office network"):
        await desk.link.turn_on()
    assert not desk.link.view.enabled and desk.listen.opened == []


async def test_a_network_without_a_router_is_known_by_its_range_and_says_so() -> None:
    desk = Desk(routers={})
    view = await desk.link.turn_on()
    assert view.state == "on" and not view.exact
    desk.network.found = [OFFICE]
    await desk.link._settle()
    assert desk.link.view.state == "elsewhere"


async def test_the_mark_of_a_network_does_not_hold_the_address_of_its_router(desk: Desk) -> None:
    await desk.link.turn_on()
    kept = str(SettingsTable(desk.database).get("phone"))
    assert "aa:bb:cc" not in kept and "aabbcc" not in kept.lower()


async def test_on_a_network_that_windows_calls_public_it_stays_closed_and_says_what_to_do(desk: Desk) -> None:
    desk.network.own = False
    view = await desk.link.turn_on()
    assert (view.enabled, view.state, view.address) == (True, "public", None)
    assert "Private network" in view.problem and desk.listen.opened == []
    # The user tells Windows that the network is their own. Asked again a little later, it opens by itself.
    desk.network.own = True
    await desk.link._settle()
    assert desk.link.view.state == "public"  # the answer of a moment ago is still believed
    assert desk.link._shared is not None
    desk.link._shared = (*desk.link._shared[:2], 0.0)
    await desk.link._settle()
    assert desk.link.view.state == "on"


async def test_a_network_that_becomes_public_closes_the_door(desk: Desk) -> None:
    await desk.link.turn_on()
    door = desk.listen.door
    desk.network.own = False
    assert desk.link._shared is not None
    desk.link._shared = (*desk.link._shared[:2], 0.0)
    await desk.link._settle()
    assert desk.link.view.state == "public" and not door.alive


async def test_the_system_is_not_asked_about_the_network_at_every_look(desk: Desk) -> None:
    """Asking Windows starts a program. Every five seconds, for ever, would be too much."""
    await desk.link.turn_on()
    asked = desk.network.asked
    for _ in range(20):
        await desk.link._settle()
    assert desk.network.asked == asked


async def test_where_the_system_does_not_say_the_router_decides_alone(desk: Desk) -> None:
    desk.network.own = None
    assert (await desk.link.turn_on()).state == "on"


async def test_a_port_that_is_taken_is_said_and_tried_again(desk: Desk) -> None:
    desk.listen.taken = {8722}
    with pytest.raises(LinkError, match="Port 8722 is used by another program"):
        await desk.link.turn_on()
    assert desk.link.view.state == "port" and desk.link.view.enabled
    desk.listen.taken = set()
    await desk.link._settle()
    assert desk.link.view.state == "on"


async def test_a_door_that_died_is_opened_again(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.listen.door.alive = False
    await desk.link._settle()
    assert desk.link.view.state == "on" and len(desk.listen.opened) == 2 and desk.listen.door.alive


# -- the certificate ------------------------------------------------------------------------------


async def test_a_key_that_is_gone_is_said_and_never_replaced_silently(desk: Desk) -> None:
    """Replacing it would make every phone distrust the computer without anybody having decided that."""
    await desk.link.turn_on()
    before = desk.link.view.fingerprint
    await desk.link.close()
    desk.secrets.remove("phone_authority")
    again = desk.start()
    await again._settle()
    assert again.view.state == "identity" and "credential store" in again.view.problem
    with pytest.raises(LinkError, match="credential store"):
        await again.turn_on()
    view = await again.renew()
    assert view.state == "on" and view.fingerprint not in {None, before}
    await again.close()


async def test_a_new_certificate_removes_every_phone(desk: Desk) -> None:
    before = (await desk.link.turn_on()).fingerprint
    desk.pair(FakePhone())
    view = await desk.link.renew()
    assert (view.state, view.phones) == ("on", [])
    assert view.fingerprint != before
    assert desk.kinds()[-2:] == ["phone.certificate", "phone.certificate.renewed"]
    assert desk.audit.read(1)[0].body == {"phones_removed": 1}


async def test_a_system_without_a_credential_store_is_said(desk: Desk) -> None:
    view = await desk.link.turn_on()
    # The tests have no credential store: the key lives until the process ends.
    assert not view.kept


# -- adding a phone -------------------------------------------------------------------------------


async def test_the_code_is_on_the_screen_with_the_address_to_open(desk: Desk) -> None:
    await desk.link.turn_on()
    view = desk.link.open_pairing()
    assert view.pairing is not None and desk.link.pairing is not None
    assert view.pairing.code == desk.link.pairing.shown
    assert view.pairing.page == f"https://192.168.1.20:8722/#{view.pairing.code}"
    assert (view.pairing.state, view.pairing.tries, view.pairing.request) == ("open", 5, None)
    assert 118 <= view.pairing.seconds <= 120


async def test_nothing_is_paired_until_the_desk_says_yes(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.link.open_pairing()
    phone = FakePhone()
    assert desk.link.pairing is not None
    desk.link.asked(desk.link.pairing.ask(desk.link.pairing.code, phone.name, phone.raw, "192.168.1.50"))
    view = desk.link.view
    assert view.pairing is not None and view.pairing.request is not None
    assert (view.pairing.request.name, view.pairing.request.address) == ("Walid's iPhone", "192.168.1.50")
    assert len(view.pairing.request.digits) == 6
    assert view.phones == []
    view = desk.link.answer(True)
    assert [(row.name, row.connected) for row in view.phones] == [("Walid's iPhone", False)]
    assert desk.link.phones.all()[0]["permissions"] == ["see"]
    assert desk.kinds()[-3:] == ["phone.pairing.opened", "phone.pairing.asked", "phone.paired"]
    said = desk.audit.read(1)[0].body
    assert said["name"] == "Walid's iPhone" and said["may"] == ["see"] and len(said["key"]) == 16


async def test_the_desk_can_refuse_and_then_nothing_is_kept(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.link.open_pairing()
    phone = FakePhone("A stranger")
    assert desk.link.pairing is not None
    desk.link.asked(desk.link.pairing.ask(desk.link.pairing.code, phone.name, phone.raw, "192.168.1.66"))
    view = desk.link.answer(False)
    assert view.phones == [] and desk.kinds()[-1] == "phone.pairing.refused"
    with pytest.raises(LinkError, match="No phone is waiting"):
        desk.link.answer(True)


async def test_an_answer_without_a_question_is_refused(desk: Desk) -> None:
    await desk.link.turn_on()
    with pytest.raises(LinkError, match="No phone is waiting"):
        desk.link.answer(True)
    desk.link.open_pairing()
    with pytest.raises(LinkError, match="No phone is waiting"):
        desk.link.answer(True)


async def test_there_is_a_limit_to_how_many_phones_are_paired(desk: Desk) -> None:
    await desk.link.turn_on()
    for number in range(PHONES):
        desk.pair(FakePhone(f"Phone {number}"))
    with pytest.raises(LinkError, match="Remove one first"):
        desk.link.open_pairing()


async def test_the_certificate_is_offered_only_while_a_phone_is_added(desk: Desk) -> None:
    await desk.link.turn_on()
    view = await desk.link.open_welcome()
    welcome = desk.listen.welcome
    assert view.welcome is not None
    assert (welcome.address, welcome.port, welcome.context) == ("192.168.1.20", 8723, None)
    assert view.welcome.page.startswith("http://192.168.1.20:8723/") and len(view.welcome.page) > 40
    assert 890 <= view.welcome.seconds <= 900
    view = await desk.link.close_welcome()
    assert view.welcome is None and not welcome.alive
    assert "phone.welcome.opened" in desk.kinds()


async def test_a_wrong_code_is_written_down(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.link.open_pairing()
    desk.link.refused("192.168.1.66", "wrong")
    assert desk.kinds()[-1] == "phone.pairing.wrong_code"
    assert desk.audit.read(1)[0].body == {"address": "192.168.1.66"}


# -- phones that are known ------------------------------------------------------------------------


async def test_a_removed_phone_is_gone_and_what_it_had_open_is_told_to_stop(desk: Desk) -> None:
    await desk.link.turn_on()
    id = desk.pair(FakePhone())
    watching = desk.link.joined(id)
    assert desk.link.view.phones[0].connected and not watching.is_set()
    assert desk.link.remove(id)
    assert watching.is_set() and desk.link.view.phones == []
    assert desk.kinds()[-1] == "phone.removed" and desk.audit.read(1)[0].body["by"] == "desk"
    assert not desk.link.remove(id)


async def test_the_desk_says_at_the_pairing_what_a_phone_may_do(desk: Desk) -> None:
    await desk.link.turn_on()
    desk.pair(FakePhone("The phone of a guest"))
    desk.pair(FakePhone(), may=("order",))
    # Who may not give orders may only watch, whatever else was ticked.
    desk.pair(FakePhone("Odd"), may=("power",))
    assert [(row.name, row.may) for row in desk.link.view.phones] == [
        ("The phone of a guest", []),
        ("Walid's iPhone", ["order"]),
        ("Odd", []),
    ]
    may = [entry.body["may"] for entry in desk.audit.read(20) if entry.kind == "phone.paired"]
    assert may == [["see"], ["see", "order"], ["see"]]


async def test_what_a_phone_may_do_is_changed_at_the_desk_and_written_down(desk: Desk) -> None:
    await desk.link.turn_on()
    id = desk.pair(FakePhone())
    before = desk.link.view.revision
    assert not desk.link.may(id, "power")
    assert desk.link.allow(id, ["power", "order"]) and desk.link.view.revision > before
    assert desk.link.view.phones[0].may == ["order", "power"] and desk.link.may(id, "power")
    assert desk.link.allow(id, []) and desk.link.view.phones[0].may == [] and not desk.link.may(id, "power")
    last, first = desk.audit.read(2)
    assert (first.kind, first.body["name"]) == ("phone.allowed", "Walid's iPhone")
    assert first.body["may"] == ["see", "order", "power"] and last.body["may"] == ["see"]
    # A phone that was removed is not brought back by it.
    desk.link.remove(id)
    assert not desk.link.allow(id, ["order"]) and desk.link.view.phones == [] and not desk.link.may(id, "order")


@pytest.mark.parametrize(
    ("may", "told"),
    [((), "It can see what NEXUS is doing."), (("order",), "It can see what NEXUS is doing, and give orders.")],
)
async def test_the_notice_says_what_the_phone_that_came_may_do(desk: Desk, may: tuple[May, ...], told: str) -> None:
    await desk.link.turn_on()
    id = desk.pair(FakePhone(), may=may)
    desk.link.joined(id)
    assert [note["body"] for note in Notifications(desk.database).recent()] == [told]


async def test_a_phone_that_watches_is_shown_and_announced_once_a_day(desk: Desk) -> None:
    await desk.link.turn_on()
    id = desk.pair(FakePhone())
    notes = Notifications(desk.database)
    first = desk.link.joined(id)
    assert desk.link.view.phones[0].connected
    assert [note["title"] for note in notes.recent()] == ["Walid's iPhone is connected"]
    second = desk.link.joined(id)
    desk.link.left(id, first)
    assert desk.link.view.phones[0].connected  # one of its two connections is still open
    desk.link.left(id, second)
    assert not desk.link.view.phones[0].connected
    desk.link.left(id, desk.link.joined(id))
    assert len(notes.recent()) == 1 and desk.kinds().count("phone.connected") == 1


async def test_the_window_hears_about_every_change(desk: Desk) -> None:
    seen = []
    async with desk.bus.subscribe() as queue:
        await desk.link.turn_on()
        id = desk.pair(FakePhone())
        desk.link.remove(id)
        await desk.link.turn_off()
        while not queue.empty():
            event = queue.get_nowait()
            if event.type == "phone.changed":
                seen.append((event.data["state"], len(event.data["phones"]), event.data["pairing"] is not None))
    assert seen[0] == ("on", 0, False) and seen[-1] == ("off", 0, False)
    assert ("on", 1, True) in seen and ("on", 0, True) in seen
    # What goes to the window never holds a key.
    assert "key" not in str(desk.link.view.model_dump())


async def test_every_change_has_a_higher_number_than_the_one_before(desk: Desk) -> None:
    """An answer that was on its way while something changed must not be taken for the newer of the two."""
    numbers = []
    async with desk.bus.subscribe() as queue:
        answered = await desk.link.turn_on()
        id = desk.pair(FakePhone())
        desk.link.joined(id)
        while not queue.empty():
            event = queue.get_nowait()
            if event.type == "phone.changed":
                numbers.append(event.data["revision"])
    assert numbers == sorted(set(numbers)) and len(numbers) >= 4
    assert answered.revision == numbers[0] and desk.link.view.revision == numbers[-1]


async def test_the_icon_near_the_clock_is_told_about_the_door_and_about_who_watches(desk: Desk) -> None:
    await desk.link.turn_on()
    id = desk.pair(FakePhone())
    watching = desk.link.joined(id)
    desk.link.left(id, watching)
    await desk.link.turn_off()
    told = [now for now, before in zip(desk.tray, [None, *desk.tray], strict=False) if now != before]
    assert told == [(True, 0), (True, 1), (True, 0), (False, 0)]


def test_the_shell_is_told_once_about_each_change() -> None:
    import io
    import json

    from nexus.infrastructure.shell import Shell

    out = io.StringIO()
    shell = Shell(out)
    for open, watching in [(True, 0), (True, 0), (True, 1), (True, 1), (False, 0)]:
        shell.phone(open, watching)
    assert [json.loads(line) for line in out.getvalue().splitlines()] == [
        {"do": "phone", "open": True, "watching": 0},
        {"do": "phone", "open": True, "watching": 1},
        {"do": "phone", "open": False, "watching": 0},
    ]


async def test_the_watch_keeps_it_in_step_and_ends_a_code_that_was_not_used(desk: Desk, monkeypatch: Any) -> None:
    monkeypatch.setattr("nexus.phone.link._EVERY", 0.01)
    await desk.link.turn_on()
    desk.link.open_pairing()
    assert desk.link.pairing is not None
    desk.link.pairing.until = 0  # two minutes later
    watch = asyncio.create_task(desk.link.run())
    await asyncio.sleep(0.1)
    assert desk.link.view.pairing is not None and desk.link.view.pairing.state == "closed"
    desk.network.found = []
    await asyncio.sleep(0.1)
    assert desk.link.view.state == "no_network"
    watch.cancel()
