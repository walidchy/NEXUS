"""Which network this computer is on, and whether it is the one where the door was turned on.

A laptop travels. A door that was opened at home must not stand open in a café, so the network is recognised
by its router, and anywhere else the door stays shut until the user opens it there.
"""

import contextlib
import ctypes
import hashlib
import ipaddress
import json
import logging
import re
import socket
import struct
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psutil

from nexus.phone.identity import PRIVATE

log = logging.getLogger(__name__)
# An address that is never given to anyone. It is only used to ask the system which card leads outside:
# nothing is sent to it.
_NOWHERE = ("198.51.100.1", 9)
# Asks Windows what the user said about each network: a public place, or one of their own. Nothing of the
# user goes into this line.
_PROFILES = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-NetConnectionProfile | "
    "Select-Object InterfaceAlias, @{n='Category';e={[int]$_.NetworkCategory}} | ConvertTo-Json -Compress"
)


def private(address: str) -> bool:
    """Whether an address belongs to a home or an office, and not to the internet or to this computer itself."""
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return False
    return found.version == 4 and any(found in network for network in PRIVATE)


@dataclass(frozen=True)
class Card:
    """One way this computer is connected: a Wi-Fi or a cable, and the address it has there."""

    name: str
    address: str
    range: str

    def holds(self, address: str) -> bool:
        with contextlib.suppress(ValueError):
            return ipaddress.ip_address(address) in ipaddress.ip_network(self.range)
        return False


@dataclass(frozen=True)
class Mark:
    """How a network is recognised. Only a digest is kept: the address of a router says where somebody lives."""

    value: str
    # By its router, which no other network has. Without one, by its range of addresses, which many share.
    exact: bool


class Network:
    """What the system says about its connections. Tests give their own."""

    def cards(self) -> list[Card]:
        """Every connection that is up and has an address of a private network."""
        up = {name: state.isup for name, state in psutil.net_if_stats().items()}
        found = []
        for name, addresses in psutil.net_if_addrs().items():
            if not up.get(name.split(":")[0], False):
                continue
            for entry in addresses:
                if entry.family != socket.AF_INET or not entry.netmask or not private(entry.address):
                    continue
                with contextlib.suppress(ValueError):
                    reach = ipaddress.ip_network(f"{entry.address}/{entry.netmask}", strict=False)
                    found.append(Card(name, entry.address, str(reach)))
        return found

    def usual(self) -> Card | None:
        """The connection that leads to the rest of the world, which is the one a phone at home shares."""
        cards = self.cards()
        outside = None
        with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(_NOWHERE)
            outside = probe.getsockname()[0]
        return next((card for card in cards if card.address == outside), cards[0] if cards else None)

    def router(self, card: Card) -> str | None:
        """The hardware address of the router behind a connection, as the system knows it."""
        try:
            if sys.platform == "win32":
                return _router_windows(card)
            if sys.platform.startswith("linux"):
                return _router_linux(card)
            if sys.platform == "darwin":
                return _router_mac(card)
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            log.info("The router of %s could not be read", card.name, exc_info=True)
        return None

    def shared(self, card: Card) -> bool | None:
        """Whether the user told the system that this network is their own, and not a public place.

        Windows asks this for every new network, and calls the answer private or public. Elsewhere, and when
        Windows does not say, nothing is known.
        """
        if sys.platform != "win32":
            return None
        return _shared(_profiles(), card)  # pragma: no cover - Windows only

    def mark(self, card: Card, salt: str) -> Mark:
        router = self.router(card)
        seen = f"router {router}" if router else f"range {card.range}"
        return Mark(hashlib.sha256(f"{salt} {seen}".encode()).hexdigest()[:32], router is not None)


def _profiles() -> str:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return ""
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PROFILES],
            capture_output=True,
            timeout=20,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.info("Windows did not say which kind of network this is: %s", error)
        return ""
    return done.stdout.decode("utf-8", "replace")


def _shared(listed: str, card: Card) -> bool | None:
    """Reads what Windows printed: one network or a list of them, each with the name of its card."""
    try:
        found = json.loads(listed.strip() or "[]")
    except ValueError:
        return None
    for entry in [found] if isinstance(found, dict) else found if isinstance(found, list) else []:
        if isinstance(entry, dict) and entry.get("InterfaceAlias") == card.name:
            # 0 is public. 1 is private, and 2 is the network of an organisation the computer belongs to.
            category = entry.get("Category")
            return {0: False, 1: True, 2: True}.get(category) if isinstance(category, int) else None
    return None


def _number(address: str) -> int:
    """An address the way Windows passes it: four bytes in network order."""
    return int(struct.unpack("<I", socket.inet_aton(address))[0])


def _router_windows(card: Card) -> str | None:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return None
    helper = ctypes.windll.iphlpapi
    # MIB_IPFORWARDROW: fourteen numbers. The fourth is the next hop on the way to an address.
    route = (ctypes.c_uint32 * 14)()
    if helper.GetBestRoute(ctypes.c_uint32(_number(_NOWHERE[0])), ctypes.c_uint32(_number(card.address)), route):
        return None
    hop = socket.inet_ntoa(struct.pack("<I", route[3]))
    if not card.holds(hop):
        return None
    hardware, length = (ctypes.c_ubyte * 8)(), ctypes.c_ulong(8)
    asked = helper.SendARP(
        ctypes.c_uint32(_number(hop)), ctypes.c_uint32(_number(card.address)), hardware, ctypes.byref(length)
    )
    if asked or length.value != 6:
        return None
    return ":".join(f"{part:02x}" for part in hardware[:6])


def _router_mac(card: Card, ask: Callable[..., str] | None = None) -> str | None:
    ask = ask or _said
    hop = re.search(r"gateway: (\S+)", ask("/sbin/route", "-n", "get", "default"))
    if hop is None or not card.holds(hop[1]):
        return None
    # It writes the numbers of an address without the zeros in front: `0:1c:42:0:0:18`.
    found = re.search(r" at ([0-9a-f]{1,2}(?::[0-9a-f]{1,2}){5}) ", ask("/usr/sbin/arp", "-n", hop[1]))
    return ":".join(part.zfill(2) for part in found[1].split(":")) if found else None


def _said(*words: str) -> str:
    return subprocess.run(words, capture_output=True, text=True, timeout=5, check=False).stdout


def _router_linux(card: Card, folder: Path = Path("/proc/net")) -> str | None:
    hop = None
    for line in (folder / "route").read_text().splitlines()[1:]:
        fields = line.split()
        # The way to everywhere: no destination, no mask, and a router to pass through.
        if len(fields) >= 8 and fields[1] == "00000000" and fields[7] == "00000000" and int(fields[3], 16) & 2:
            found = socket.inet_ntoa(struct.pack("<I", int(fields[2], 16)))
            if card.holds(found):
                hop = found
                break
    if hop is None:
        return None
    for line in (folder / "arp").read_text().splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 4 and fields[0] == hop and fields[3] != "00:00:00:00:00:00":
            return fields[3].lower()
    return None
