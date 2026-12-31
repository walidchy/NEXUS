"""Runs every part of the hands-free voice once, on sound made here, and says which ones work.

It is for the built program: a detector whose file was left out of the installer passes every test of the
source, and fails only on the computer of the user. `nexus selftest` runs this in the packaged service.
The same goes for the page of Phone Link and for the library that makes its certificate, so they are tried too,
for the time zones a model asks the clock about, which Windows does not bring along, for what reads a calendar, and for
what writes the picture of a window.
"""

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date

import numpy as np

from nexus.infrastructure import sound
from nexus.infrastructure.sound import BLOCK
from nexus.voice.claps import Claps
from nexus.voice.echo import Echo
from nexus.voice.ending import Ending
from nexus.voice.wake import DETECTORS, MODELS, RATE, Ears, Listener, heads

_QUIET = np.random.default_rng(7).normal(0, 40, RATE * 3).astype(np.int16)


@dataclass(frozen=True)
class Check:
    name: str
    detail: str
    fine: bool
    # Without it NEXUS cannot be called by voice as it should. The rest is said, and does not fail the check.
    needed: bool = True


def _tried(name: str, needed: bool, work: Callable[[], str]) -> Check:
    try:
        return Check(name, work(), True, needed)
    except (FileNotFoundError, ValueError, sound.SoundError) as error:
        return Check(name, str(error), False, needed)
    except Exception as error:
        return Check(name, f"{type(error).__name__}: {error}", False, needed)


def _embedding() -> str:
    if not (MODELS / "embedding.onnx").is_file():
        raise FileNotFoundError("the network that turns sound into numbers is not part of this build")
    seen = Ears().embeddings(_QUIET)
    if seen.ndim != 2 or seen.shape[1] != 96 or not len(seen) or not np.isfinite(seen).all():
        raise ValueError(f"unexpected output {seen.shape}")
    return f"{len(seen)} looks at 3 s of sound, 96 numbers each"


def _claps() -> str:
    claps = Claps()
    if not (MODELS / "claps.npz").is_file():
        raise FileNotFoundError("the clap detector is not part of this build")
    names = claps._clap.names
    if claps.hear(_QUIET):
        raise ValueError("heard two claps in a quiet room")
    return f"loaded ({', '.join(names)}), silent in a quiet room"


def _listener() -> tuple[Listener, list[str]]:
    missing = [name for name in DETECTORS if not (MODELS / name).is_file()]
    if missing:
        raise FileNotFoundError(f"a wake phrase detector is not part of this build: {', '.join(missing)}")
    names = [name for head in heads() for name in head.names]
    return Listener(Ears(), heads(), dict.fromkeys(names, 0.8)), names


def _phrases() -> str:
    listener, names = _listener()
    if listener.hear(_QUIET) is not None:
        raise ValueError("heard its name in a quiet room")
    return f"loaded ({', '.join(names)}), silent in a quiet room"


def _somebody() -> str:
    from nexus.voice.engine import detector

    ear = detector(0.5)
    for at in range(0, len(_QUIET) - 511, 512):
        ear.accept_waveform(_QUIET[at : at + 512].astype(np.float32) / 32768)
        if ear.is_speech_detected():
            raise ValueError("heard somebody speak in a quiet room")
    return "loaded, silent in a quiet room"


def _ending() -> str:
    ending = Ending(MODELS / "ending.onnx")
    ending.load()
    began = time.perf_counter()
    chance = ending.chance(_QUIET.astype(np.float32) / 32768)
    took = 1000 * (time.perf_counter() - began)
    if chance is None:
        raise FileNotFoundError("the network that hears whether a sentence is over is not part of this build")
    if not 0 <= chance <= 1:
        raise ValueError(f"unexpected output {chance}")
    return f"one look takes {took:.0f} ms"


def _cost() -> str:
    """What waiting for a call costs: both detectors on half a minute of sound, block by block, as a microphone gives it."""
    (listener, _), claps = _listener(), Claps()
    noise = np.random.default_rng(11).normal(0, 300, RATE * 30).astype(np.int16)
    listener.hear(noise[:BLOCK])  # the first look reads the network from the disk
    began = time.perf_counter()
    for at in range(BLOCK, len(noise) - BLOCK + 1, BLOCK):
        listener.hear(noise[at : at + BLOCK])
        claps.hear(noise[at : at + BLOCK])
    took = time.perf_counter() - began
    return f"30 s of sound in {took:.2f} s, which is {took / 30 * 100:.1f}% of one processor core"


def _own_voice() -> str:
    """What NEXUS plays is taken out of what it hears: six seconds of syllables, back after a tenth of a second."""
    if not (MODELS / "apart.npz").is_file():
        raise FileNotFoundError("the network that tells its own voice from others is not part of this build")
    chance, long = np.random.default_rng(13), RATE * 6 // BLOCK * BLOCK
    played = (chance.normal(0, 0.1, long) * np.sin(np.arange(long) * np.pi * 4 / RATE) ** 2).astype(np.float32)
    room = np.concatenate([np.zeros(RATE // 10), chance.normal(0, 1, 800) * np.exp(-np.arange(800) / 160)])
    heard = np.convolve(played, room / np.sqrt((room**2).sum()) / 2)[:long] + chance.normal(0, 0.0005, long)
    blocks = np.round(heard * 32768).astype(np.int16).reshape(-1, BLOCK)
    echo, began = Echo(MODELS), time.perf_counter()
    left = [echo.clean(block, far).sound for block, far in zip(blocks, played.reshape(-1, BLOCK), strict=True)]
    took = time.perf_counter() - began
    half = len(blocks) // 2
    before, after = (np.mean(np.square(np.stack(rows[half:]), dtype=np.float64)) for rows in (list(blocks), left))
    less = 10 * np.log10(before / max(after, 1e-3))
    if not less > 15:
        raise ValueError(f"its own voice is only {less:.0f} dB softer after it was taken away")
    return f"{less:.0f} dB softer, for {took / 6 * 100:.1f}% of one processor core while it speaks"


def _speech() -> str:
    import sherpa_onnx

    return f"sherpa-onnx {sherpa_onnx.__version__}"


def _system() -> str:
    if not sound.available():
        raise sound.SoundError("no sound system that NEXUS can use")
    return "PortAudio is here"


def _devices() -> str:
    found = sound.SystemMicrophone().devices()
    if not found:
        raise sound.SoundError("no microphone is connected")
    return f"{len(found)} microphone{'s' * (len(found) != 1)}"


def _phone() -> str:
    """The page a phone is shown is in this build, and a certificate can be made and used here."""
    from nexus.phone.door import pages
    from nexus.phone.identity import Identity
    from nexus.phone.welcome import PAGE

    if not PAGE.is_file():
        raise FileNotFoundError("the page with the certificate is not part of this build")
    found, _ = pages()
    identity = Identity.create("selftest")
    identity.context("192.168.1.20")
    return f"{len(found)} files of the page, a certificate was made and loaded"


def _picture() -> str:
    """A window can be shown to a model that sees: what writes its picture is in this build."""
    from nexus.infrastructure.hands import Drawn
    from nexus.infrastructure.vision import for_a_model

    look = for_a_model(Drawn(np.zeros((1080, 1920, 3), dtype=np.uint8)))
    if not look.data or max(look.width, look.height) > 1568:
        raise ValueError(f"unexpected picture of {look.width} by {look.height} points")
    return f"1920 by 1080 points are shown as {look.width} by {look.height}"


def _others() -> str:
    """What reads and presses in the windows of other programs is in this build. Whether the user lets it is not asked."""
    from nexus.infrastructure.hands import current_hands

    hands = current_hands()
    if not hands.reach:
        raise ValueError("NEXUS cannot work in the windows of other programs on this system")
    if sys.platform == "darwin":
        from nexus.infrastructure.hosts import macos_control
        from nexus.security.keychain import MacKeychain

        assert macos_control
        MacKeychain().entries()  # the list of them asks nobody
    return f"{len(hands.windows())} windows are open"


def _brain() -> str:
    """What a model works with is in this build: its tools, and the time zones, which Windows does not have."""
    from zoneinfo import ZoneInfo

    from nexus.tools import build_registry

    offered = [tool.name for tool in build_registry() if tool.offered]
    if "shell.run" not in offered or "web.fetch" not in offered:
        raise ValueError("the tools of the assistant are not part of this build")
    zone = ZoneInfo("Asia/Tokyo")
    return f"{len(offered)} tools for a model, and the clock knows {zone.key}"


# Nine o'clock in Morocco, which went back to the time of Greenwich in September 2026.
_LESSON = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//NEXUS//Selftest//EN
BEGIN:VEVENT
UID:lesson
DTSTAMP:20261228T000000Z
DTSTART;TZID=Africa/Casablanca:20270111T090000
DTEND;TZID=Africa/Casablanca:20270111T100000
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:Algorithms
END:VEVENT
END:VCALENDAR
"""


def _day() -> str:
    """What reads a calendar is in this build, with its time zones, and what a mail server is known by."""
    from nexus.infrastructure import calendars, mailbox

    calendar, _ = calendars.parsed(_LESSON.replace("\n", "\r\n"))
    lessons = calendars.between(calendar, date(2027, 1, 1), date(2027, 1, 31))
    hours = {f"{lesson.begins.astimezone(UTC):%H:%M}" for lesson in lessons}
    if len(lessons) != 3 or hours != {"09:00"}:
        raise ValueError(f"a lesson of three weeks was read as {len(lessons)}, at {', '.join(sorted(hours))}")
    known = len(mailbox.verified().get_ca_certs())
    if not known:
        raise FileNotFoundError("the authorities that vouch for a mail server are not part of this build")
    return f"a lesson every week was read, and {known} authorities vouch for a mail server"


def run() -> list[Check]:
    return [
        _tried("Speech library", True, _speech),
        _tried("Sound to numbers", True, _embedding),
        _tried("Two claps", True, _claps),
        _tried("Wake phrases", True, _phrases),
        _tried("Somebody speaks", True, _somebody),
        _tried("End of a sentence", True, _ending),
        _tried("Cost of waiting for a call", False, _cost),
        _tried("Its own voice taken away", True, _own_voice),
        # On Windows and on a Mac the sound system comes with NEXUS. Elsewhere it belongs to the computer.
        _tried("Sound system", sys.platform != "linux", _system),
        _tried("Microphone", False, _devices),
        _tried("Phone Link", True, _phone),
        _tried("Tools and time zones", True, _brain),
        _tried("Calendar and mail", True, _day),
        _tried("Picture of a window", True, _picture),
        _tried("Other programs", sys.platform == "darwin", _others),
    ]
