"""Which network this computer is on: read from the system, and never the address of a stranger."""

import os
import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from nexus.phone import network
from nexus.phone.network import Card, Network, private


@pytest.mark.parametrize(
    "address", ["10.0.0.1", "10.255.255.254", "172.16.0.1", "172.31.255.254", "192.168.0.1", "192.168.255.254"]
)
def test_addresses_of_a_home_or_an_office_are_private(address: str) -> None:
    assert private(address)


@pytest.mark.parametrize(
    "address",
    [
        "8.8.8.8",
        "127.0.0.1",
        "0.0.0.0",
        "169.254.10.10",  # an address a computer gives itself when nobody gave it one
        "100.64.0.1",  # shared by the customers of an internet provider
        "172.15.255.255",
        "172.32.0.1",
        "192.169.0.1",
        "192.0.2.2",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:192.168.1.5",
        "192.168.1",
        "192.168.1.256",
        "localhost",
        "",
    ],
)
def test_everything_else_is_not(address: str) -> None:
    assert not private(address)


def _system(
    monkeypatch: pytest.MonkeyPatch, cards: dict[str, list[tuple[Any, str, str | None]]], down: tuple[str, ...] = ()
) -> None:
    monkeypatch.setattr(
        network.psutil,
        "net_if_addrs",
        lambda: {
            name: [SimpleNamespace(family=f, address=a, netmask=m) for f, a, m in found]
            for name, found in cards.items()
        },
    )
    monkeypatch.setattr(
        network.psutil,
        "net_if_stats",
        lambda: {name.split(":")[0]: SimpleNamespace(isup=name not in down) for name in cards},
    )


def test_the_cards_are_those_that_are_up_and_have_a_private_address(monkeypatch: pytest.MonkeyPatch) -> None:
    _system(
        monkeypatch,
        {
            "Loopback": [(socket.AF_INET, "127.0.0.1", "255.0.0.0")],
            "Wi-Fi": [(socket.AF_INET, "192.168.1.20", "255.255.255.0"), (socket.AF_INET6, "fe80::1", None)],
            "Ethernet": [(socket.AF_INET, "10.4.0.7", "255.255.0.0")],
            "Mobile": [(socket.AF_INET, "100.70.1.2", "255.255.255.252")],
            "Direct": [(socket.AF_INET, "8.8.4.4", "255.255.255.0")],
            "Unplugged": [(socket.AF_INET, "192.168.9.9", "255.255.255.0")],
            "Self": [(socket.AF_INET, "169.254.3.3", "255.255.0.0")],
            "Odd": [(socket.AF_INET, "192.168.7.7", None)],
        },
        down=("Unplugged",),
    )
    assert Network().cards() == [
        Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24"),
        Card("Ethernet", "10.4.0.7", "10.4.0.0/16"),
    ]


def test_the_usual_card_is_the_one_that_leads_outside(monkeypatch: pytest.MonkeyPatch) -> None:
    _system(
        monkeypatch,
        {
            "Ethernet": [(socket.AF_INET, "10.4.0.7", "255.255.0.0")],
            "Wi-Fi": [(socket.AF_INET, "192.168.1.20", "255.255.255.0")],
        },
    )

    class Probe:
        def __init__(self, *_: Any) -> None: ...

        def __enter__(self) -> "Probe":
            return self

        def __exit__(self, *_: Any) -> None: ...

        def connect(self, where: tuple[str, int]) -> None:
            assert where[0] == "198.51.100.1"  # an address nobody has: nothing is sent

        def getsockname(self) -> tuple[str, int]:
            return ("192.168.1.20", 50000)

    monkeypatch.setattr(network.socket, "socket", Probe)
    assert Network().usual() == Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")


def test_without_a_way_outside_the_first_card_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    _system(monkeypatch, {"Ethernet": [(socket.AF_INET, "10.4.0.7", "255.255.0.0")]})

    def unreachable(*_: Any) -> Any:
        raise OSError("Network is unreachable")

    monkeypatch.setattr(network.socket, "socket", unreachable)
    assert Network().usual() == Card("Ethernet", "10.4.0.7", "10.4.0.0/16")
    _system(monkeypatch, {})
    assert Network().usual() is None


def test_a_card_knows_which_addresses_are_on_its_network() -> None:
    card = Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")
    assert card.holds("192.168.1.50") and card.holds("192.168.1.20")
    assert not card.holds("192.168.2.50") and not card.holds("8.8.8.8") and not card.holds("127.0.0.1")
    assert not card.holds("not an address") and not card.holds("")


# -- the router -----------------------------------------------------------------------------------

ROUTES = """Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0
wlan0\t0001A8C0\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0
"""
NEIGHBOURS = """IP address       HW type     Flags       HW address            Mask     Device
192.168.1.1      0x1         0x2         AA:BB:CC:00:00:01     *        wlan0
192.168.1.50     0x1         0x2         11:22:33:44:55:66     *        wlan0
"""


def _proc(folder: Path, routes: str = ROUTES, neighbours: str = NEIGHBOURS) -> Path:
    (folder / "route").write_text(routes)
    (folder / "arp").write_text(neighbours)
    return folder


def test_the_router_is_found_where_linux_writes_it(tmp_path: Path) -> None:
    card = Card("wlan0", "192.168.1.20", "192.168.1.0/24")
    assert network._router_linux(card, _proc(tmp_path)) == "aa:bb:cc:00:00:01"


def test_a_router_of_another_network_is_not_taken_for_this_one(tmp_path: Path) -> None:
    card = Card("eth1", "10.4.0.7", "10.4.0.0/16")
    assert network._router_linux(card, _proc(tmp_path)) is None


def test_a_router_that_has_not_answered_yet_is_not_guessed(tmp_path: Path) -> None:
    card = Card("wlan0", "192.168.1.20", "192.168.1.0/24")
    silent = NEIGHBOURS.replace("AA:BB:CC:00:00:01", "00:00:00:00:00:00")
    assert network._router_linux(card, _proc(tmp_path, neighbours=silent)) is None
    assert network._router_linux(card, _proc(tmp_path, routes=ROUTES.splitlines()[0] + "\n")) is None


def test_what_cannot_be_read_is_no_router_and_no_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(card: Card) -> str:
        raise OSError("no such file")

    monkeypatch.setattr(network, "_router_linux", broken)
    monkeypatch.setattr(network, "_router_windows", broken)
    assert Network().router(Card("wlan0", "192.168.1.20", "192.168.1.0/24")) is None


# -- what Windows was told about the network --------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "own"),
    [
        ('{"InterfaceAlias":"Wi-Fi","Category":1}', True),
        ('{"InterfaceAlias":"Wi-Fi","Category":0}', False),
        ('{"InterfaceAlias":"Wi-Fi","Category":2}', True),
        ('[{"InterfaceAlias":"Ethernet","Category":1},{"InterfaceAlias":"Wi-Fi","Category":0}]', False),
        ('[{"InterfaceAlias":"Ethernet","Category":0}]', None),
        ('{"InterfaceAlias":"Wi-Fi","Category":"Private"}', None),
        ('{"InterfaceAlias":"Wi-Fi"}', None),
        ("", None),
        ("Get-NetConnectionProfile : not recognized", None),
        ("null", None),
        ('"Wi-Fi"', None),
    ],
)
def test_what_windows_prints_about_a_network_is_read_and_never_guessed(printed: str, own: bool | None) -> None:
    assert network._shared(printed, Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")) is own


@pytest.mark.skipif(sys.platform == "win32", reason="Only Windows has this notion")
def test_other_systems_say_nothing_about_it() -> None:
    assert Network().shared(Card("wlan0", "192.168.1.20", "192.168.1.0/24")) is None


# -- the mark of a network ------------------------------------------------------------------------


class Known(Network):
    def __init__(self, router: str | None) -> None:
        self.found = router

    def router(self, card: Card) -> str | None:
        return self.found


def test_two_networks_with_the_same_addresses_have_different_marks() -> None:
    """Most homes use 192.168.1.x. What tells them apart is the router."""
    card = Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")
    home, cafe = Known("aa:bb:cc:00:00:01").mark(card, "door_1"), Known("de:ad:be:ef:00:99").mark(card, "door_1")
    assert home.value != cafe.value and home.exact and cafe.exact
    assert Known("aa:bb:cc:00:00:01").mark(card, "door_1") == home
    # A new address from the same router is the same network.
    assert Known("aa:bb:cc:00:00:01").mark(Card("Wi-Fi", "192.168.1.77", "192.168.1.0/24"), "door_1") == home


def test_the_mark_does_not_let_anyone_read_the_router_back() -> None:
    card = Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24")
    mark = Known("aa:bb:cc:00:00:01").mark(card, "door_1")
    assert len(mark.value) == 32 and "aabbcc000001" not in mark.value
    # Another computer that sees the same router does not get the same mark.
    assert Known("aa:bb:cc:00:00:01").mark(card, "door_2").value != mark.value


def test_without_a_router_the_range_is_the_mark_and_it_says_so() -> None:
    home = Known(None).mark(Card("Wi-Fi", "192.168.1.20", "192.168.1.0/24"), "door_1")
    other = Known(None).mark(Card("Wi-Fi", "192.168.8.20", "192.168.8.0/24"), "door_1")
    assert not home.exact and home.value != other.value


# -- on the machine that runs the tests -------------------------------------------------------------


def test_this_machine_can_be_asked() -> None:
    """Nothing is assumed about the machine, except that asking does not fail."""
    found = Network()
    cards = found.cards()
    assert all(private(card.address) and card.holds(card.address) for card in cards)
    usual = found.usual()
    assert usual is None or usual in cards
    for card in cards:
        router = found.router(card)
        assert router is None or len(router.split(":")) == 6
        print(f"{sys.platform}: {card.name} {card.range} router {'found' if router else 'not found'}")


@pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("GITHUB_ACTIONS"), reason="Checks the Windows calls on GitHub"
)
def test_windows_tells_which_router_is_behind_the_usual_card() -> None:  # pragma: no cover
    """The calls into Windows cannot be tried anywhere else. The machine of GitHub has a router."""
    found = Network()
    usual = found.usual()
    assert usual is not None
    router = found.router(usual)
    assert router is not None and len(router.split(":")) == 6 and router != "00:00:00:00:00:00"
    assert found.mark(usual, "door_1").exact
    # And Windows says what kind of network it is, in a form that is understood.
    own = found.shared(usual)
    print(f"Windows calls the network of {usual.name} {'private' if own else 'public'}")
    assert own in {True, False}
