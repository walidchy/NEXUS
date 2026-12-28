"""The voice NEXUS belongs to, if whoever that is wants it to know.

They say three sentences. A small network makes a few hundred numbers of each, which tell one voice from another and
cannot be turned back into speech. Their mean is kept in one file on this computer and nowhere else, and the sentences are
not kept at all. It makes NEXUS surer of a call in that voice, and less sure of one in another, such as a television's.

It is never a permission. A voice can be imitated and recorded, so what NEXUS asks before it does it, it asks everybody.
"""

import json
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import numpy as np

from nexus.infrastructure.downloads import Downloads
from nexus.infrastructure.sound import RATE, Wave

log = logging.getLogger(__name__)

PART, PACK = "voice-print", "print"
# What is said once. Each holds a call: later it is a call that is compared with them.
SENTENCES: dict[str, tuple[str, ...]] = {
    "en": (
        "Hey Jarvis, what is the weather like today?",
        "Wake up Jarvis, open my downloads folder.",
        "Hey Jarvis, remind me to call my brother tonight.",
    ),
    "fr": (
        "Hey Jarvis, quel temps fait-il aujourd'hui ?",
        "Wake up Jarvis, ouvre mon dossier de téléchargements.",
        "Hey Jarvis, rappelle-moi d'appeler mon frère ce soir.",
    ),
    "ary": (
        "Hey Jarvis, kidayr l-jaw lyoum?",
        "Fi9 Jarvis, 7ell liya l-dossier dyal t-telechargements.",
        "Hey Jarvis, fekkerni n3ayyet l khouya had l-lil.",
    ),
}
SHORTEST = 1.2  # seconds of speech: less than that is no sentence
_TOGETHER = 0.4  # how alike the three have to be, to be one person near this microphone

Numbers = np.ndarray[Any, np.dtype[np.float32]]


class Owner:
    def __init__(self, downloads: Downloads) -> None:
        self._downloads = downloads
        # Beside the database, and not among the models: it is about a person.
        self._file = downloads.folder.parent / "voice-print.json"
        self._network: Any = None
        self._print: Numbers | None = None
        self._lock = threading.Lock()
        self.changed: Callable[[bool], object] = lambda known: None
        self._read()

    def _read(self) -> None:
        try:
            kept = json.loads(self._file.read_text(encoding="utf-8"))
            if kept["part"] == PART:
                self._print = np.asarray(kept["numbers"], np.float32)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("The print of the owner's voice could not be read")

    @property
    def known(self) -> bool:
        """Whether there is a print, and the network it is compared with."""
        return self._print is not None and self._downloads.has(PART)

    # -- learning -----------------------------------------------------------------------------

    async def get(self) -> str | None:
        """Fetch the network, once. Returns what went wrong, or nothing."""
        return await self._downloads.fetch(PACK)

    def sentences(self, language: str) -> tuple[str, ...]:
        return SENTENCES.get(language, SENTENCES["en"])

    def study(self, sound: Wave, named: bool, before: list[Numbers]) -> tuple[Numbers | None, str]:
        """One sentence that was read aloud, as numbers, or why it is no use. `named` says that a call was in it."""
        if len(sound) < SHORTEST * RATE:
            return None, "That was very short. Read the whole sentence, please."
        if not named:
            return None, "That did not sound like the sentence. Once more, please."
        found = self.numbers(sound)
        if before and float(np.mean(before, axis=0) @ found) < _TOGETHER:
            return None, "That sounded like another voice. Once more, please, where nobody else speaks."
        return found, ""

    def keep(self, prints: list[Numbers]) -> None:
        mean = np.mean(prints, axis=0)
        self._print = np.asarray(mean / np.linalg.norm(mean), np.float32)
        made = {
            "part": PART,
            "made": datetime.now(UTC).isoformat(),
            "numbers": [round(float(n), 5) for n in self._print],
        }
        fresh = self._file.with_suffix(".new")
        fresh.write_text(json.dumps(made), encoding="utf-8")
        fresh.replace(self._file)
        self.changed(True)

    def forget(self) -> None:
        """Nothing of it is left on this computer."""
        self._file.with_suffix(".new").unlink(missing_ok=True)
        self._file.unlink(missing_ok=True)
        if self._print is not None:
            self._print = None
            self.changed(False)

    # -- comparing ----------------------------------------------------------------------------

    def numbers(self, sound: Wave) -> Numbers:
        """What tells this voice from another, as numbers of length one."""
        import sherpa_onnx

        with self._lock:
            if self._network is None:
                self._network = sherpa_onnx.SpeakerEmbeddingExtractor(
                    sherpa_onnx.SpeakerEmbeddingExtractorConfig(str(self._downloads.path(PART)), num_threads=1)
                )
            stream = self._network.create_stream()
            stream.accept_waveform(RATE, sound)
            stream.input_finished()
            found = np.asarray(self._network.compute(stream), np.float32)
        return np.asarray(found / max(1e-6, float(np.linalg.norm(found))), np.float32)

    def alike(self, sound: Wave) -> float | None:
        """How much this voice is like the owner's: 1 is the same sound, 0 another person. None when nobody knows."""
        if not self.known or self._print is None:
            return None
        try:
            return float(self.numbers(sound) @ self._print)
        except Exception:
            log.exception("Two voices could not be compared")
            return None

    def release(self) -> None:
        """Gives the memory of the network back."""
        with self._lock:
            self._network = None
