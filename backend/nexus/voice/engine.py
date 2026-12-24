"""Speech in and out with sherpa-onnx: Silero finds the voice, Whisper reads it, Piper answers.

Sound is handled in memory and dropped. Nothing is written to disk and nothing leaves the computer.
"""

import asyncio
import io
import re
import threading
import wave
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from rapidfuzz import fuzz

from nexus.domain.language.lexicon import WAKE_WORDS
from nexus.domain.language.text import fold
from nexus.infrastructure.downloads import PACKS, Downloads
from nexus.settings import SettingsStore

RATE = 16_000
_WINDOW = 512
_FOLLOW_UP_SECONDS = 8.0


class VoiceError(Exception):
    """Why NEXUS cannot hear or speak right now."""


@dataclass(frozen=True, slots=True)
class Heard:
    text: str
    language: str
    seconds: float


class VoiceEngine:
    """Loads each model on first use and keeps it. One lock per model: they are not reentrant."""

    def __init__(self, downloads: Downloads, settings: SettingsStore) -> None:
        self._downloads, self._settings = downloads, settings
        self._recogniser: Any = None
        self._speakers: dict[str, Any] = {}
        self._hearing, self._speaking = threading.Lock(), threading.Lock()

    def status(self) -> dict[str, Any]:
        try:
            import sherpa_onnx  # noqa: F401
        except ImportError:
            return {"available": False, "ears": False, "voices": []}
        return {
            "available": True,
            "ears": self._downloads.ready("ears"),
            "voices": [pack.id for pack in PACKS.values() if pack.kind == "voice" and self._downloads.ready(pack.id)],
        }

    # -- hearing ------------------------------------------------------------------------------

    def _load_ears(self) -> Any:
        if self._recogniser is None:
            if not self._downloads.ready("ears"):
                raise VoiceError("Hearing is not installed. Get it in Settings, under Voice.")
            import sherpa_onnx

            folder = self._downloads.path("whisper-base")
            self._recogniser = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=str(folder / "base-encoder.int8.onnx"),
                decoder=str(folder / "base-decoder.int8.onnx"),
                tokens=str(folder / "base-tokens.txt"),
                language="",
                num_threads=2,
            )
        return self._recogniser

    def _transcribe(self, samples: np.ndarray) -> Heard:
        with self._hearing:
            recogniser = self._load_ears()
            stream = recogniser.create_stream()
            stream.accept_waveform(RATE, samples)
            recogniser.decode_stream(stream)
            result = stream.result
        text = _clean(result.text)
        language = str(getattr(result, "lang", "") or "").strip("<|>") or "en"
        return Heard(text, language, round(len(samples) / RATE, 2))

    async def transcribe(self, samples: np.ndarray) -> Heard:
        return await asyncio.to_thread(self._transcribe, samples)

    def session(self, mode: Literal["push", "wake"]) -> "Session":
        if not self._downloads.ready("ears"):
            raise VoiceError("Hearing is not installed. Get it in Settings, under Voice.")
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(self._downloads.path("silero-vad"))
        config.silero_vad.threshold = 0.5
        config.silero_vad.min_silence_duration = 0.6 if mode == "push" else 0.8
        config.silero_vad.min_speech_duration = 0.2
        config.silero_vad.max_speech_duration = 20.0
        config.sample_rate = RATE
        return Session(self, sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=40), mode)

    # -- speaking -----------------------------------------------------------------------------

    def _speaker(self, language: str) -> Any:
        chosen = self._settings.current.voice
        wanted = chosen.french if language == "fr" else chosen.english
        ready = [
            pack.id
            for pack in PACKS.values()
            if pack.kind == "voice"
            and pack.language == ("fr" if language == "fr" else "en")
            and self._downloads.ready(pack.id)
        ]
        voice = wanted if wanted in ready else ready[0] if ready else None
        if voice is None:
            raise VoiceError("No voice is installed for this language.")
        if voice not in self._speakers:
            import sherpa_onnx

            folder = self._downloads.path(voice)
            model = next(folder.glob("*.onnx"))
            self._speakers[voice] = sherpa_onnx.OfflineTts(
                sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=str(model), tokens=str(folder / "tokens.txt"), data_dir=str(folder / "espeak-ng-data")
                        ),
                        num_threads=2,
                    ),
                    max_num_sentences=1,
                )
            )
        return self._speakers[voice]

    def _speak(self, text: str, language: str) -> bytes:
        with self._speaking:
            audio = self._speaker(language).generate(
                spoken(text, language), sid=0, speed=self._settings.current.voice.speed
            )
        samples = np.asarray(audio.samples, dtype=np.float32)
        return to_wav(samples, audio.sample_rate)

    async def speak(self, text: str, language: str) -> bytes:
        return await asyncio.to_thread(self._speak, text[:1200], language)


class Session:
    """One open microphone. Feed it sound, read what it understood."""

    def __init__(self, engine: VoiceEngine, detector: Any, mode: Literal["push", "wake"]) -> None:
        self._engine, self._detector, self.mode = engine, detector, mode
        self._left = np.zeros(0, dtype=np.float32)
        self._speech = False
        self._awake_for = 0.0

    def feed(self, block: bytes) -> tuple[bool | None, list[np.ndarray]]:
        """Returns whether speech began or ended, and the finished utterances."""
        sound = np.frombuffer(block[: len(block) - len(block) % 2], dtype=np.int16)
        samples: np.ndarray = sound.astype(np.float32) / np.float32(32768)
        self._awake_for = max(0.0, self._awake_for - len(samples) / RATE)
        samples = np.concatenate([self._left, samples])
        whole = len(samples) - len(samples) % _WINDOW
        for start in range(0, whole, _WINDOW):
            self._detector.accept_waveform(samples[start : start + _WINDOW])
        self._left = samples[whole:]
        speech = bool(self._detector.is_speech_detected())
        change = speech if speech != self._speech else None
        self._speech = speech
        return change, list(self._finished())

    def flush(self) -> list[np.ndarray]:
        """The user let go of the button: what was said so far is the whole order."""
        self._detector.flush()
        return list(self._finished())

    def _finished(self) -> Iterator[np.ndarray]:
        while not self._detector.empty():
            yield np.asarray(self._detector.front.samples, dtype=np.float32)
            self._detector.pop()

    async def understand(self, samples: np.ndarray) -> tuple[Heard | None, bool]:
        """The order, and whether the wake word was just said. In wake mode the rest is dropped."""
        heard = await self._engine.transcribe(samples)
        if not heard.text:
            return None, False
        if self.mode == "push":
            return heard, False
        order, called = after_wake_word(heard.text)
        if called and not order:
            self._awake_for = _FOLLOW_UP_SECONDS
            return None, True
        if called:
            return Heard(order, heard.language, heard.seconds), True
        if self._awake_for > 0:
            self._awake_for = 0.0
            return heard, False
        return None, False


def after_wake_word(text: str) -> tuple[str, bool]:
    """`Hey, Nexus, open Chrome` → (`open Chrome`, True). Small hearing mistakes are forgiven."""
    pieces = list(re.finditer(r"[^\W_]+", text))
    for index, piece in enumerate(pieces[:4]):
        word = fold(piece.group())
        # Whisper sometimes writes "next us" or "Nex's" for a name it does not know.
        pair = word + (fold(pieces[index + 1].group()) if index + 1 < len(pieces) else "")
        single = max(fuzz.ratio(word, name) for name in WAKE_WORDS) >= 80
        double = not single and max(fuzz.ratio(pair, name) for name in WAKE_WORDS) >= 83
        if single or double:
            end = pieces[index + 1].end() if double else piece.end()
            return text[end:].strip(" ,.!?;:-–"), True
    return "", False


# What Whisper writes when it hears silence, breathing or music.
_NOISE = re.compile(
    r"(?i)^\W*(?:thank you(?: for watching)?|thanks for watching|you|bye|sous-titres.*|merci d'avoir regardé.*|\[.*\]|\(.*\)|♪.*)\W*$"
)


def _clean(text: str) -> str:
    text = " ".join(text.split())
    return "" if not re.search(r"\w", text) or _NOISE.match(text) else text


def spoken(text: str, language: str) -> str:
    """Written signs as words, so a voice does not trip over them."""
    percent = " pour cent" if language == "fr" else " percent"
    text = re.sub(r"\s?%", percent, text)
    text = re.sub(r"(\d)\s?(?:GB|Go)\b", r"\1 gigaoctets" if language == "fr" else r"\1 gigabytes", text)
    text = re.sub(r"\[\d+\]", "", text)
    text = re.sub(r"https?://\S+", "un lien" if language == "fr" else "a link", text)
    return re.sub(r"[“”«»*_`#]", "", text).strip()


def to_wav(samples: np.ndarray, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()
