"""Files between a phone and this computer.

What a phone sends lands in one folder, `Downloads/NEXUS`, under the last part of the name it gave, and never in place of
a file that is there. It came from outside, so it is treated like any other download.

What goes to a phone is one file that an order named and a step of a plan offered. A phone cannot ask for a path: it only
sees the name, and asks for the pieces of what lies ready for it.
"""

import contextlib
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NamedTuple

from nexus.domain.clock import new_id

FOLDER = "NEXUS"
# The largest file, and how much of one comes in one message.
MOST, PIECE = 200 * 1024**2, 4 * 1024**2
# Files that one phone sends at the same time, and files that lie ready for it.
AT_ONCE = 4
# Seconds without a word after which half a file is thrown away, and for which a finished one is remembered.
PATIENCE = 180.0
# Seconds for which a file lies ready for a phone.
READY = 1800.0
# What has to stay free on the disk.
_SPARE = 500 * 1024**2
_DEVICE = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")


class Declined(Exception):
    """A file that is not taken or not given, and why, in one word that the page knows."""

    def __init__(self, why: Literal["large", "space", "many", "gone", "order"]) -> None:
        super().__init__(why)
        self.why = why


class Way(NamedTuple):
    """How far a file is: the piece that comes next, and the file itself once all of it is here."""

    next: int
    path: Path | None = None
    # Whether this very piece completed it. A phone that did not hear so asks again, and is told the same.
    arrived: bool = False


@dataclass
class _Coming:
    """A file on its way here."""

    name: str
    size: int
    part: Path
    at: float
    next: int = 0
    got: int = 0


@dataclass(frozen=True)
class Offer:
    """A file that lies ready for one phone. It is given only as it was when it was offered."""

    path: Path
    size: int
    changed: int
    until: float
    id: str = field(default_factory=lambda: new_id("file"))


def plain_name(said: str) -> str:
    """The name a file gets here: the last part of what the phone said, without anything a system reads as more."""
    last = re.split(r"[\\/]", unicodedata.normalize("NFC", said))[-1]
    # A sign that turns the direction of writing makes `photo<sign>gpj.exe` look like a picture.
    last = "".join(sign for sign in last if not unicodedata.category(sign).startswith("C"))
    last = re.sub(r'[<>:"|?*]', "_", last).strip(". ")
    if not last:
        return "file"
    last = Path(last).stem[:100].rstrip(". ") + Path(last).suffix[:20]
    return f"_{last}" if _DEVICE.match(last) else last


class Parcels:
    """What touches the disk is called from a thread, one at a time: a piece that comes twice must not be written twice."""

    def __init__(self, downloads: Path, clock: Callable[[], float] = time.monotonic) -> None:
        self.folder, self._clock = downloads / FOLDER, clock
        self._lock = threading.RLock()
        self._coming: dict[tuple[str, str], _Coming] = {}
        # What has arrived, so that a phone which did not hear the last answer can ask again.
        self._came: dict[tuple[str, str], tuple[Way, float]] = {}
        self._offers: dict[str, list[Offer]] = {}

    # -- to this computer -------------------------------------------------------------------------

    def begin(self, phone: str, key: str, name: str, size: int) -> Way:
        """A phone wants to send a file, which it calls `key`. The same key again goes on where it was."""
        with self._lock:
            self._tidy()
            if came := self._came.get((phone, key)):
                return came[0]
            known = self._coming.get((phone, key))
            if known is not None and (known.name, known.size) == (plain_name(name), size):
                known.at = self._clock()
                return Way(known.next)
            if size > MOST:
                raise Declined("large")
            if sum(1 for sender, _ in self._coming if sender == phone) >= AT_ONCE:
                raise Declined("many")
            self.folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.folder).free < size + _SPARE:
                raise Declined("space")
            part = self.folder / f".{new_id('parcel')}.part"
            part.touch(exist_ok=False)
            self._coming[phone, key] = _Coming(plain_name(name), size, part, self._clock())
            return Way(0)

    def take(self, phone: str, key: str, number: int, piece: bytes) -> Way:
        """The next piece of a file."""
        with self._lock:
            if came := self._came.get((phone, key)):
                return came[0]
            coming = self._coming.get((phone, key))
            if coming is None:
                raise Declined("gone")
            coming.at = self._clock()
            if number == coming.next - 1:
                return Way(coming.next)  # the answer to this piece was lost, and the phone sent it again
            if number != coming.next:
                raise Declined("order")
            if coming.got + len(piece) > coming.size or (not piece and coming.size):
                self._drop((phone, key))
                raise Declined("large")
            with coming.part.open("ab") as file:
                file.write(piece)
            coming.got, coming.next = coming.got + len(piece), coming.next + 1
            if coming.got < coming.size:
                return Way(coming.next)
            whole = Way(coming.next, self._settle(coming))
            del self._coming[phone, key]
            self._came[phone, key] = whole, self._clock()
            return whole._replace(arrived=True)

    def _settle(self, coming: _Coming) -> Path:
        """Give the whole file its name, or the next one that is free."""
        wanted = self.folder / coming.name
        for number in range(1, 1000):
            path = wanted if number == 1 else wanted.with_name(f"{wanted.stem} ({number}){wanted.suffix}")
            try:
                path.open("xb").close()  # whoever comes first has the name
            except FileExistsError:
                continue
            coming.part.replace(path)
            _from_elsewhere(path)
            return path
        raise Declined("many")

    # -- to a phone -------------------------------------------------------------------------------

    def offer(self, phone: str, path: Path) -> Offer:
        """Lay a file ready for this phone."""
        seen = path.stat()
        if seen.st_size > MOST:
            raise Declined("large")
        offer = Offer(path, seen.st_size, seen.st_mtime_ns, self._clock() + READY)
        mine = [other for other in self.offers(phone) if other.path != path]
        self._offers[phone] = [*mine, offer][-AT_ONCE:]
        return offer

    def offers(self, phone: str) -> list[Offer]:
        return [offer for offer in self._offers.get(phone, []) if offer.until > self._clock()]

    def piece(self, phone: str, id: str, number: int) -> bytes:
        """One piece of a file that lies ready for this phone."""
        offer = next((offer for offer in self.offers(phone) if offer.id == id), None)
        if offer is None or number * PIECE > offer.size:
            raise Declined("gone")
        try:
            seen = offer.path.stat()
            if (seen.st_size, seen.st_mtime_ns) != (offer.size, offer.changed):
                raise Declined("gone")
            with offer.path.open("rb") as file:
                file.seek(number * PIECE)
                return file.read(PIECE)
        except OSError as error:
            raise Declined("gone") from error

    def busy(self, phone: str) -> bool:
        """Whether a file of this phone is on its way."""
        old = self._clock() - PATIENCE
        return any(sender == phone and coming.at >= old for (sender, _), coming in list(self._coming.items()))

    def withdraw(self, phone: str, id: str = "") -> None:
        """The phone has it, or does not want it. Without an id nothing lies ready for this phone any more."""
        left = [offer for offer in self._offers.get(phone, []) if id and offer.id != id]
        if left:
            self._offers[phone] = left
        else:
            self._offers.pop(phone, None)

    # -- keeping order ----------------------------------------------------------------------------

    def forget(self, phone: str) -> None:
        """A phone was removed: half of a file is of no use, and nothing lies ready for it."""
        self.withdraw(phone)
        with self._lock:
            for known in [known for known in self._coming if known[0] == phone]:
                self._drop(known)

    def _drop(self, known: tuple[str, str]) -> None:
        with contextlib.suppress(OSError):
            self._coming.pop(known).part.unlink()

    def _tidy(self) -> None:
        old = self._clock() - PATIENCE
        for known in [known for known, coming in self._coming.items() if coming.at < old]:
            self._drop(known)
        self._came = {known: came for known, came in self._came.items() if came[1] >= old}
        # What a NEXUS that was switched off in the middle has left behind.
        kept = {coming.part for coming in self._coming.values()}
        for part in self.folder.glob(".parcel_*.part"):
            with contextlib.suppress(OSError):
                if part not in kept and time.time() - part.stat().st_mtime > 3600:
                    part.unlink()


def _from_elsewhere(path: Path) -> None:
    """The system warns before it opens a program that carries this mark, as for one from the internet."""
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            Path(f"{path}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n", encoding="ascii")
    if sys.platform == "darwin":
        mark = f"0081;{int(time.time()):08x};NEXUS;"
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run(["/usr/bin/xattr", "-w", "com.apple.quarantine", mark, str(path)], timeout=10, check=False)
