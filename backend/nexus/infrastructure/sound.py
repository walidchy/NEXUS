"""The microphone and the loudspeaker of this computer, through PortAudio.

The service owns both, so NEXUS can be called while its window is closed. Sound goes from here to the
detectors in memory. Nothing in this file writes to a disk.
"""

import logging
import sys
import threading
from collections.abc import Callable
from math import gcd
from typing import Any, Protocol
from weakref import WeakSet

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

    def follow(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        """The same, right behind what is playing and without a gap. Where nothing plays any more, it begins at once."""

    def stop(self) -> None: ...

    def sent(self) -> Wave:
        """What went out since somebody last asked, at 16 kHz and as loud as it was played. Silence counts too. While
        the loudspeaker is closed there is nothing."""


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
        _asks_the_user()
        if self._stream is None:
            # A headset plugged in after the start is only seen after this, and it takes every open line with it.
            for line in list(_LINES):
                line.close()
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


_ASKED = threading.Event()
_NOT_ASKED_YET, _ALLOWED = 0, 3


def _asks_the_user() -> None:
    """macOS asks the user before a program hears something, and only once. Without a yes the microphone opens all the
    same, and gives nothing but silence. So that is looked up first."""
    if sys.platform != "darwin":
        return
    try:
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
    except ImportError:  # a checkout without that part
        return
    state = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)
    if state == _NOT_ASKED_YET:
        if not _ASKED.is_set():
            _ASKED.set()
            AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, lambda granted: None)
        raise SoundError("macOS asks whether NEXUS may use the microphone. Choose Allow, and it hears you.")
    if state != _ALLOWED:
        raise SoundError(_NOT_ALLOWED)


_NOT_ALLOWED = (
    "macOS does not let NEXUS use the microphone. Allow it in System Settings, Privacy & Security, Microphone."
    if sys.platform == "darwin"
    else "Windows does not let NEXUS use the microphone. Allow it in Settings, Privacy, Microphone."
)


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
        return _NOT_ALLOWED
    log.warning("The microphone did not open: %s", error)
    return "The microphone could not be opened. Another program may be using it alone."


def at_16k(sound: Wave, rate: int) -> Wave:
    """The same sound with 16,000 samples a second, neither earlier nor later."""
    if rate == RATE:
        return sound
    up, down = RATE // gcd(rate, RATE), rate // gcd(rate, RATE)
    # Whole steps of both rates, with silence behind them, so that the end does not run into the beginning.
    steps = len(sound) // down + 9
    while _rough(steps):
        steps += 1
    spectrum = np.fft.rfft(sound, steps * down)[: steps * up // 2 + 1]
    slower = np.fft.irfft(spectrum, steps * up) * (up / down)
    return np.asarray(slower[: -(-len(sound) * up // down)], np.float32)


def _rough(number: int) -> bool:
    """Whether a number has factors that make a Fourier transform slow."""
    for factor in (2, 3, 5):
        while number % factor == 0:
            number //= factor
    return number > 1


class _Piece:
    """One sound on its way out."""

    def __init__(self, sound: Wave, slow: Wave, done: Callable[[], None]) -> None:
        self.sound, self.slow, self._done = sound, slow, done
        self.begin: int | None = None
        """The frame of the line it began with. Until the sound card asks for it, nobody knows."""
        self.end = len(sound)
        """How much of it goes out. Less than all of it, once it was stopped."""
        self._over = threading.Lock()

    def over(self) -> None:
        if self._over.acquire(blocking=False):
            self._done()


class SystemLoudspeaker:
    """A line to the loudspeaker that stays open between two sentences, and closes when nothing more is said.

    A line that is opened anew for every sentence brings each of them back to the microphone after another time. As
    long as it stays the same one, what was learned about the way through the room stays true (`nexus.voice.echo`).
    """

    # Seconds of silence, after which it closes by itself: as long as a conversation waits for the next sentence. In the
    # first second of a new line the canceller does not know yet how late the echo is, and NEXUS took its own voice for
    # somebody else's and stopped in the middle of a word.
    _STAYS = 60.0

    def __init__(self) -> None:
        self._stream: Any = None
        # Seconds a sound takes to leave, by the account of the device that last played one.
        self.latency = 0.0
        self._lock = threading.Lock()
        self._rate = 0
        # What is on its way out, one behind the other, and what `sent` has not told to the end yet.
        self._queue: list[_Piece] = []
        self._pieces: list[_Piece] = []
        self._out = self._told = self._still = 0
        # How often the sound card had to wait for its next piece. Each time, what was heard is not what was sent.
        self.waits = 0
        _LINES.add(self)

    def play(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        ready = np.clip(sound * volume, -1, 1).astype(np.float32)
        piece = _Piece(ready, at_16k(ready, rate), done)
        if self._stream is None or not self._stream.active or rate != self._rate:
            self.close()
            self._open(rate)
        with self._lock:
            before, self._queue = self._queue, [piece]
            self._cut(before)
            self._pieces.append(piece)
        for one in before:
            one.over()

    def follow(self, sound: Wave, rate: int, volume: float, done: Callable[[], None]) -> None:
        ready = np.clip(sound * volume, -1, 1).astype(np.float32)
        piece = _Piece(ready, at_16k(ready, rate), done)
        with self._lock:
            goes_on = bool(self._queue) and rate == self._rate
            if goes_on:
                self._queue.append(piece)
                self._pieces.append(piece)
        if not goes_on:
            self.play(sound, rate, volume, done)

    def _open(self, rate: int) -> None:
        library = _library()
        # A sound begins only where a frame of the line is a sample at 16 kHz too, so that `sent` is exact.
        step = rate // gcd(rate, RATE)

        def fill(out: Any, frames: int, time: Any, status: Any) -> None:
            out[:] = 0
            over: list[_Piece] = []
            if status:
                self.waits += 1
            with self._lock:
                now = free = self._out
                self._out += frames
                self._still = 0 if self._queue else self._still + frames
                for piece in self._queue:
                    if piece.begin is None:
                        piece.begin = -(-max(now, free) // step) * step
                    at, free = now - piece.begin, piece.begin + len(piece.sound)
                    part = piece.sound[max(0, at) : max(0, at + frames)]
                    begin = min(max(0, -at), frames)
                    out[begin : begin + len(part), 0] = part[: frames - begin]
                    # The last sample was handed over, and has left once the device has gone through what it holds.
                    if at + frames >= len(piece.sound) + int(self.latency * rate):
                        over.append(piece)
                    if free >= now + frames:
                        break
                self._queue = [piece for piece in self._queue if piece not in over]
            for piece in over:
                piece.over()
            if self._still > self._STAYS * rate:
                raise library.CallbackStop

        def ended() -> None:
            """The device went away, or nothing was said for a while."""
            with self._lock:
                left, self._queue = self._queue, []
            for piece in left:
                piece.over()

        try:
            stream = library.OutputStream(
                samplerate=rate,
                blocksize=rate // 50,
                channels=1,
                dtype="float32",
                callback=fill,
                finished_callback=ended,
                latency="low",
            )
            with self._lock:
                self._rate, self._pieces = rate, []
                self._out = self._told = self._still = 0
            stream.start()
        except (library.PortAudioError, ValueError) as error:
            raise SoundError("No loudspeaker is connected.") from error
        self._stream, self.latency = stream, float(stream.latency)

    def stop(self) -> None:
        """Silence from now on. What the device already holds, less than a tenth of a second, is still heard."""
        with self._lock:
            left, self._queue = self._queue, []
            self._cut(left)
        for piece in left:
            piece.over()

    def _cut(self, pieces: list[_Piece]) -> None:
        for piece in pieces:
            piece.end = 0 if piece.begin is None else min(piece.end, max(0, self._out - piece.begin))

    def sent(self) -> Wave:
        with self._lock:
            if self._stream is None or not self._stream.active:
                return np.zeros(0, np.float32)
            upto = self._out * RATE // self._rate
            told, self._told = self._told, upto
            out = np.zeros(upto - told, np.float32)
            for piece in self._pieces:
                if piece.begin is None:
                    continue
                begin = piece.begin * RATE // self._rate - told
                part = piece.slow[max(0, -begin) : max(0, min(piece.end * RATE // self._rate, len(out) - begin))]
                out[max(0, begin) : max(0, begin) + len(part)] += part
            self._pieces = [
                piece
                for piece in self._pieces
                if piece.begin is None or (piece.begin + piece.end) * RATE // self._rate >= upto
            ]
            return out

    def close(self) -> None:
        self.stop()
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.abort()
            stream.close()


_LINES: "WeakSet[SystemLoudspeaker]" = WeakSet()
"""Every line there is. The sound library can only look for new devices when none of them is open."""
