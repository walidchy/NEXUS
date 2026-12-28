"""George: a British man, for English.

It is one of the voices of Kokoro-82M by hexgrad (Apache-2.0), in the smallest form that is as good as the whole of it,
92 MB. It runs through the same engine as the detectors, and says a sentence in two thirds of the time it takes to hear
it on a slow processor with two threads. It speaks English and nothing else.
"""

import json
import re
from typing import Any

import numpy as np

from nexus.infrastructure import hardware
from nexus.infrastructure.downloads import Downloads
from nexus.voice.pronounce import Pronunciation

RATE = 24_000
# He is louder than the other voices by three decibels.
_LEVEL = 0.7
# So many signs the voice reads at once. A longer sentence is said in two breaths.
_AT_ONCE = 480
_A_BREATH = re.compile(r"(?<=[.!?;:,]) |(?<=\w) ")


class George:
    pack = "voice-george"

    def __init__(self, downloads: Downloads) -> None:
        self._downloads = downloads
        self._session: Any = None
        self._voice = np.zeros((0, 1, 256), np.float32)
        self._signs: dict[str, int] = {}
        self._pronounce: Pronunciation | None = None

    @property
    def ready(self) -> bool:
        return self._downloads.ready(self.pack)

    @property
    def loaded(self) -> bool:
        return self._session is not None

    def load(self) -> None:
        if self._session is not None:
            return
        import onnxruntime

        folder = self._downloads.path("george")
        options = onnxruntime.SessionOptions()
        # Somebody waits for the first sentence, so up to four cores share it. That lasts as long as the sentence.
        options.intra_op_num_threads, options.inter_op_num_threads = max(2, min(4, hardware.cores().all)), 1
        # Threads that wait for the next sentence at full speed keep a processor busy for nothing. Memory that is kept
        # for it is three times what the voice needs.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_cpu_mem_arena = False
        self._signs = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        self._voice = np.fromfile(folder / "voices" / "bm_george.bin", np.float32).reshape(-1, 1, 256)
        self._pronounce = Pronunciation(self._downloads.path("english-words") / "lexicon-gb-en.txt")
        self._session = onnxruntime.InferenceSession(
            str(folder / "onnx" / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def close(self) -> None:
        self._session = self._pronounce = None

    def say(self, text: str, speed: float = 1.0) -> np.ndarray:
        """The samples of a text, `RATE` of them a second."""
        self.load()
        assert self._pronounce is not None
        said = [self._breath(part, speed) for part in _in_breaths(self._pronounce(text))]
        return _LEVEL * np.concatenate(said) if said else np.zeros(0, np.float32)

    def _breath(self, sounds: str, speed: float) -> np.ndarray:
        signs = [self._signs[sign] for sign in sounds if sign in self._signs]
        if not signs:
            return np.zeros(0, np.float32)
        # How a voice sounds depends a little on how much it has to say.
        manner = self._voice[min(len(signs), len(self._voice) - 1)]
        heard = self._session.run(
            None,
            {
                "input_ids": np.array([[0, *signs, 0]], np.int64),
                "style": manner,
                "speed": np.array([speed], np.float32),
            },
        )
        return np.asarray(heard[0], np.float32).reshape(-1)


def _in_breaths(sounds: str) -> list[str]:
    """A text that is too long for one breath, cut behind a full stop or a comma, or between two words at last."""
    parts: list[str] = []
    while len(sounds) > _AT_ONCE:
        cuts = [found.end() for found in _A_BREATH.finditer(sounds, 0, _AT_ONCE)]
        stops = [cut for cut in cuts if sounds[cut - 2] in ".!?;:," and cut > _AT_ONCE // 3]
        cut = (stops or cuts or [_AT_ONCE])[-1]
        parts.append(sounds[:cut].strip())
        sounds = sounds[cut:]
    return [*parts, sounds.strip()] if sounds.strip() else parts
