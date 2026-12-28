"""The two hearings: one for English and French, one for Moroccan Darija with French and English words in it.

Both turn sound into text on this computer, and hold their model in memory only while a conversation goes on.
"""

import base64
import io
import re
import time
import wave
from typing import Any, ClassVar, Protocol

import httpx
import numpy as np

from nexus.infrastructure.downloads import Downloads
from nexus.infrastructure.leash import Leash
from nexus.infrastructure.llama import Engine, EngineError, launch

RATE = 16_000


class VoiceError(Exception):
    """Why NEXUS cannot hear or speak right now."""


class Hearing(Protocol):
    """`name` is what was just called with the sound that follows, or nothing."""

    pack: ClassVar[str]
    called: ClassVar[str]

    @property
    def loaded(self) -> bool: ...

    def load(self) -> None: ...

    def read(self, samples: np.ndarray, name: str) -> str: ...

    def read_call(self, samples: np.ndarray) -> str:
        """The same for something that may have been a call: whatever sounds like its name is written as its name."""
        ...

    def close(self) -> None: ...


class Parakeet:
    """English, French and 23 other European languages. It has never seen an Arabic letter."""

    pack: ClassVar[str] = "ears"
    called: ClassVar[str] = "Parakeet"
    # Its two names, in the pieces it writes them in, and how much sooner it writes them when it is told to expect them.
    # What an Arabic accent makes of “Hey Jarvis” is “Hi jar fees” otherwise. In 500 sentences in which nobody said a
    # name, it wrote none, at 5 as at 3.
    _NAMES, _SOONER = "▁J ar vis/▁Ne x us", 4.0

    def __init__(self, downloads: Downloads) -> None:
        self._downloads = downloads
        self._recogniser: Any = None

    @property
    def loaded(self) -> bool:
        return self._recogniser is not None

    def load(self) -> None:
        if self._recogniser is not None:
            return
        import sherpa_onnx

        folder = self._downloads.path("parakeet")
        self._recogniser = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"),
            tokens=str(folder / "tokens.txt"),
            num_threads=2,
            model_type="nemo_transducer",
            # It keeps four readings of a sentence until its end. Only so can it be told what to expect.
            decoding_method="modified_beam_search",
            max_active_paths=4,
            hotwords_score=self._SOONER,
            modeling_unit="",
        )

    def read(self, samples: np.ndarray, name: str) -> str:
        return self._read(samples, self._NAMES if name else None)

    def read_call(self, samples: np.ndarray) -> str:
        return self._read(samples, self._NAMES)

    def _read(self, samples: np.ndarray, names: str | None) -> str:
        self.load()
        stream = self._recogniser.create_stream(names)
        stream.accept_waveform(RATE, np.concatenate([samples, np.zeros(RATE // 2, np.float32)]))  # room for the end
        self._recogniser.decode_stream(stream)
        text = " ".join(_ACCENT.sub("frontend", stream.result.text).split())
        return "" if _NOISE.match(text) else text

    def close(self) -> None:
        self._recogniser = None


# English words of the trade, as they are written when they are said with a French accent.
_ACCENT = re.compile(r"(?i)\bfront(?:ant|an|on|and)s?\b")
# What this one writes when it hears breathing or music.
_NOISE = re.compile(
    r"(?i)^\W*(?:thank you(?: for watching)?|thanks for watching|you|bye|okay|oh|hm+|merci d'avoir regardé.*|\[.*\]|\(.*\)|♪.*)\W*$"
)


class Fihria:
    """fihrIA-ASR, made for Darija as it is spoken: Moroccan, with French and English words in one sentence.

    It is a language model that takes sound, so it runs on the engine that thinks, in a process of its own.
    """

    pack: ClassVar[str] = "ears-darija"
    called: ClassVar[str] = "fihrIA-ASR"
    # In front of every text, and stuck to it: “language DarijaOpen Spotify”. For a whole sentence in English it says
    # “language English”, in 10 of 32 recordings of people who spoke it.
    _MARK = re.compile(
        r"^\s*language\s+(?:None|Darija|Arabic|English|French|Spanish|Portuguese|Italian|German|Dutch|Turkish|Persian"
        r"|Hindi|Indonesian|Malay|Russian|Chinese|Cantonese|Japanese|Korean|[A-Z][a-z]+(?=[A-Z\s\u0600-\u06ff]|$))"
    )
    _PATIENCE = 60.0

    def __init__(self, downloads: Downloads) -> None:
        self._downloads, self._leash = downloads, Leash()
        self._engine: Engine | None = None
        self._client: httpx.Client | None = None

    @property
    def loaded(self) -> bool:
        return self._engine is not None and self._engine.alive

    def load(self) -> None:
        if self.loaded:
            return
        self.close()
        folder = self._downloads.path("fihria")
        try:
            self._engine = launch(
                self._downloads.path("engine"),
                self._leash,
                folder / "fihria-asr-0.6b-Q4_K_M.gguf",
                2048,
                *("--mmproj", str(folder / "mmproj-fihria-asr-0.6b-BF16.gguf"), "--no-mmproj-offload"),
            )
        except EngineError as error:
            raise VoiceError(f"The hearing did not start: {error}.") from error
        self._client = httpx.Client(
            base_url=self._engine.address, headers=self._engine.headers, timeout=self._PATIENCE, trust_env=False
        )
        self._wait(self._engine, self._client)

    def _wait(self, engine: Engine, client: httpx.Client) -> None:
        until = time.monotonic() + self._PATIENCE
        while time.monotonic() < until:
            if not engine.alive:
                self.close()
                raise VoiceError("The hearing stopped while it was read. There may not be enough free memory.")
            try:
                if client.get("/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        self.close()
        raise VoiceError("The hearing took too long to start.")

    def read(self, samples: np.ndarray, name: str) -> str:
        self.load()
        assert self._client is not None
        sound = {"data": base64.b64encode(to_wav(samples, RATE)).decode(), "format": "wav"}
        asked = {
            "messages": [
                # Told that the name was just said, it writes the name. It is told so only when that is true.
                {"role": "system", "content": name},
                {"role": "user", "content": [{"type": "input_audio", "input_audio": sound}]},
            ],
            "temperature": 0,
            # Nobody says more than this in the time, so a model that repeats itself is stopped.
            "max_tokens": 40 + 14 * len(samples) // RATE,
        }
        try:
            answer = self._client.post("/v1/chat/completions", json=asked)
            answer.raise_for_status()
            text = str(answer.json()["choices"][0]["message"]["content"] or "")
        except (httpx.HTTPError, ValueError, LookupError, TypeError) as error:
            self.close()  # the next sentence starts it anew
            raise VoiceError("The hearing did not answer. Say it once more.") from error
        return " ".join(self._MARK.sub("", text, count=1).split())

    def read_call(self, samples: np.ndarray) -> str:
        """It has heard Moroccans say the name, and writes it where it is not told to. Told so, it writes it anywhere."""
        return self.read(samples, "")

    def close(self) -> None:
        engine, self._engine = self._engine, None
        client, self._client = self._client, None
        if client:
            client.close()
        if engine:
            engine.stop()


def to_wav(samples: np.ndarray, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()
