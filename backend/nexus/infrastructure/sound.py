"""The microphone and the loudspeaker of this computer, through PortAudio.

The service owns both, so NEXUS can be called while its window is closed. Sound goes from here to the
detectors in memory. Nothing in this file writes to a disk.
"""

import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

import numpy as np

log = logging.getLogger(__name__)
RATE = 16_000
BLOCK = 1_280
"""80 ms, what the wake detector looks at."""

Pcm = np.ndarray[Any, np.dtype[np.int16]]
Wave = np.ndarray[Any, np.dtype[np.float32]]


class SoundError(Exception):
    """Why there is no microphone or no loudspeaker."""


class Microphone(Protocol):
    def open(
        self,
        device: str,
        hear: Callable[[Pcm], None],
        lost: Callable[[], None],
        plain: Callable[[Pcm], None] | None = None,
    ) -> bool:
        """`hear` gets a block of 16 kHz sound at a time, on a thread of the audio system.

        `plain` gets the same sound as it was before the computer cleaned it. True when there is a way to that."""

    def close(self) -> None: ...

    def devices(self) -> list[str]: ...


class Loudspeaker(Protocol):
    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        """Begins at once and calls `done` when the last sample is out, also after `stop`."""

    def stop(self) -> None: ...


def _library() -> Any:
    try:
        import sounddevice
    except (ImportError, OSError) as error:  # OSError: the PortAudio library itself is missing
        raise SoundError("This computer has no sound system that NEXUS can use.") from error
    return sounddevice


def available() -> bool:
    try:
        _library()
    except SoundError:
        return False
    return True


# What PortAudio calls `eStreamOptionRaw`: Windows leaves out the effects of the driver. sounddevice has no word for it.
_RAW = 1


class SystemMicrophone:
    def __init__(self) -> None:
        self._stream: Any = None
        self._plain: Any = None
        self._lock = threading.Lock()

    def devices(self) -> list[str]:
        library = _library()
        host = library.query_hostapis(library.default.hostapi)["name"]
        names = [
            str(device["name"])
            for device in library.query_devices()
            if device["max_input_channels"] > 0 and library.query_hostapis(device["hostapi"])["name"] == host
        ]
        return list(dict.fromkeys(names))

    def open(
        self,
        device: str,
        hear: Callable[[Pcm], None],
        lost: Callable[[], None],
        plain: Callable[[Pcm], None] | None = None,
    ) -> bool:
        library = _library()
        self.close()
        if self._stream is None:
            # A headset plugged in after the start is only seen after this.
            library._terminate()
            library._initialize()

        closing = threading.Event()

        def ended() -> None:
            if not closing.is_set():
                lost()

        try:
            stream = library.RawInputStream(
                samplerate=RATE,
                blocksize=BLOCK,
                device=_chosen(library, device),
                channels=1,
                dtype="int16",
                callback=_to(hear),
                finished_callback=ended,
            )
            stream.start()
        except (library.PortAudioError, ValueError) as error:
            raise SoundError(_reason(error)) from error
        beside = self._open_plain(library, device, plain) if plain else None
        with self._lock:
            self._stream, self._closing, self._plain = stream, closing, beside
        return beside is not None

    def _open_plain(self, library: Any, device: str, hear: Callable[[Pcm], None]) -> Any:
        """The same microphone a second time, as Windows gives it to a program that wants no cleaning.

        A laptop takes out of the sound what is not a voice. That helps the hearing, but to a cleaner two claps are noise:
        of the pairs that the detector knows, RNNoise leaves one in ten close by and none from further away. A driver that
        has no such way says so, and then there is only the cleaned sound."""
        number = _in_wasapi(library, device)
        if number is None:
            return None
        try:
            settings = library.WasapiSettings(auto_convert=True)
            settings._streaminfo.streamOption = _RAW
            stream = library.RawInputStream(
                samplerate=RATE,
                blocksize=BLOCK,
                device=number,
                channels=1,
                dtype="int16",
                callback=_to(hear),
                extra_settings=settings,
            )
            stream.start()
        except (library.PortAudioError, ValueError, TypeError, AttributeError) as error:
            log.info("The microphone cannot be heard without its cleaning: %s", error)
            return None
        return stream

    def close(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
            beside, self._plain = self._plain, None
        for line in filter(None, (beside, stream)):
            self._closing.set()
            line.abort()
            line.close()


def _to(hear: Callable[[Pcm], None]) -> Callable[..., None]:
    def ready(block: Any, frames: int, time: Any, status: Any) -> None:
        hear(np.frombuffer(block, dtype=np.int16).copy())

    return ready


def _in_wasapi(library: Any, name: str) -> int | None:
    """The number under which the newer sound system of Windows knows this microphone. Elsewhere there is none."""
    host = next((number for number, api in enumerate(library.query_hostapis()) if "WASAPI" in api["name"]), None)
    if host is None:
        return None
    chosen = _chosen(library, name)
    if chosen is None:
        usual = int(library.query_hostapis(host)["default_input_device"])
        return usual if usual >= 0 else None
    # The older one, through which the microphone is opened, cuts every name off after 31 letters.
    devices = enumerate(library.query_devices())
    same = (number for number, found in devices if found["hostapi"] == host and str(found["name"]).startswith(name))
    return next((number for number in same if library.query_devices(number)["max_input_channels"] > 0), None)


def _chosen(library: Any, name: str) -> int | None:
    """The number of the microphone with this name, or nothing for the one the system uses by itself.

    The name is looked up here and never handed to the library: Windows lists one microphone several times, once
    for each of its sound systems, and a name alone then fits several. A name that fits none is one from another
    time: a microphone that was unplugged, or the word an earlier version kept for "the usual one". That is no
    reason to stay deaf, so the usual one is opened.
    """
    if not name:
        return None
    host = library.default.hostapi
    for number, found in enumerate(library.query_devices()):
        if found["max_input_channels"] > 0 and found["hostapi"] == host and str(found["name"]) == name:
            return number
    log.info("The microphone that was chosen is not connected (%s). The usual one is used.", name)
    return None


def _reason(error: Exception) -> str:
    text = str(error).casefold()
    if "no default input" in text or "querying device -1" in text or "invalid number of channels" in text:
        return "No microphone is connected."
    if "access" in text or "denied" in text or "unanticipated host error" in text:
        return "Windows does not let NEXUS use the microphone. Allow it in Settings, Privacy, Microphone."
    log.warning("The microphone did not open: %s", error)
    return "The microphone could not be opened. Another program may be using it alone."


class SystemLoudspeaker:
    def __init__(self) -> None:
        self._stream: Any = None
        # Seconds a sound takes to leave, by the account of the device that last played one.
        self.latency = 0.0
        self._lock = threading.Lock()

    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        library = _library()
        self.stop()
        ready = np.clip(sound * volume, -1, 1).astype(np.float32).reshape(-1, 1)
        place = 0

        def fill(out: Any, frames: int, time: Any, status: Any) -> None:
            nonlocal place
            piece = ready[place : place + frames]
            out[: len(piece)] = piece
            out[len(piece) :] = 0
            place += frames
            if place >= len(ready):
                raise library.CallbackStop

        try:
            stream = library.OutputStream(
                samplerate=rate, channels=1, dtype="float32", callback=fill, finished_callback=done, latency="low"
            )
            stream.start()
        except (library.PortAudioError, ValueError) as error:
            raise SoundError("No loudspeaker is connected.") from error
        with self._lock:
            self._stream = stream
            self.latency = float(stream.latency)

    def stop(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is not None:
            stream.abort()
            stream.close()
