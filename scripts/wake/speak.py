"""Lets several hundred synthetic voices say the wake phrases and the sentences that must not wake NEXUS.

    python speak.py <folder with the voices> <folder for the sounds> [part/parts] [wake, fi9 or over]

Voices come from https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models. Some are kept apart: the
detector never learns from them, so they show how it does with people it has not met.
"""

import json
import random
import sys
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import sherpa_onnx
from phrases import CALLS, DETECTORS, NEAR, OTHERS, OVER, SHORT
from scipy.signal import resample_poly

RATE = 16000


@dataclass(frozen=True)
class Speaker:
    voice: str
    language: str
    id: int
    test: bool
    takes: int
    others: float
    """How large a part of the other sentences this speaker says."""


ARABIC_ACCENT_KEPT_APART = {3, 18}  # ZHAA and YBAA of L2-ARCTIC


def speakers(folder: Path) -> Iterator[Speaker]:
    for id in range(904):
        yield Speaker("vits-piper-en_US-libritts_r-medium", "en", id, id % 8 == 0, 1, 0.03)
    for id in range(109):
        yield Speaker("vits-piper-en_GB-vctk-medium", "en", id, id % 3 == 0, 2, 0.1)
    for id in range(24):
        yield Speaker("vits-piper-en_US-l2arctic-medium", "en", id, id in ARABIC_ACCENT_KEPT_APART | {0, 2, 4, 16, 17, 22}, 8, 0.4)
    for id in range(18):
        yield Speaker("vits-piper-en_US-arctic-medium", "en", id, False, 3, 0.2)
    for id in range(4):
        yield Speaker("vits-piper-en_GB-semaine-medium", "en", id, False, 4, 0.2)
    for voice, ids, test in (
        ("vits-piper-fr_FR-siwis-medium", 1, False),
        ("vits-coqui-fr-css10", 1, False),
        ("vits-piper-fr_FR-tom-medium", 1, True),
    ):
        for id in range(ids):
            yield Speaker(voice, "fr", id, test, 24, 1.0)
    for id in range(2):
        yield Speaker("vits-piper-fr_FR-upmc-medium", "fr", id, id == 1, 24, 1.0)
    yield Speaker("vits-piper-ar_JO-kareem-medium", "ar", 0, True, 20, 1.0)
    for voice, language, ids, test in (
        ("vits-piper-es_ES-sharvard-medium", "es", 2, False),
        ("vits-piper-es_MX-claude-high", "es", 1, True),
        ("vits-piper-it_IT-paola-medium", "it", 1, False),
        ("vits-piper-it_IT-riccardo-x_low", "it", 1, False),
        ("vits-piper-pt_BR-faber-medium", "pt", 1, False),
        ("vits-piper-tr_TR-dfki-medium", "tr", 1, True),
        ("vits-piper-ro_RO-mihai-medium", "ro", 1, False),
        ("vits-piper-ca_ES-upc_ona-medium", "ca", 1, False),
        ("vits-piper-de_DE-thorsten_emotional-medium", "de", 8, False),
        ("vits-piper-hi_IN-pratham-medium", "hi", 1, False),
        ("vits-piper-fa_IR-amir-medium", "fa", 1, False),
    ):
        for id in range(ids):
            yield Speaker(voice, language, id, test, 12 if ids < 4 else 3, 0)
    for id in range(20):  # the American and British voices of Kokoro
        yield Speaker("kokoro-int8-multi-lang-v1_0", "en", id, id % 5 == 0, 3, 0.05)
    for id in (28, 29, 30, 31, 32):  # one French, two Hindi and two Italian ones, reading English
        yield Speaker("kokoro-int8-multi-lang-v1_0", "en", id, False, 3, 0.05)
    # The ten voices NEXUS speaks with. It must know its own phrases in their mouths too.
    for id in range(10):
        for language in ("en", "fr", "ar", "es", "it", "pt"):
            yield Speaker("supertonic", language, id, id in {2, 7, 9}, 6, 0.5 if language in OTHERS else 0)


def for_darija(folder: Path) -> Iterator[Speaker]:
    """The phrase in Darija is said by the same people, and most often by those who speak Arabic."""
    yield Speaker("vits-piper-ary_MA-darija-medium", "ar", 0, False, 160, 1.0)
    for speaker in speakers(folder):
        yield replace(speaker, takes=speaker.takes * 5, others=1.0) if speaker.language == "ar" else speaker


def over_nexus(folder: Path) -> Iterator[Speaker]:
    """Who speaks over NEXUS: everybody whose language it speaks, and of the many English voices every fourth."""
    yield Speaker("vits-piper-ary_MA-darija-medium", "ar", 0, False, 10, 0)
    for index, speaker in enumerate(speakers(folder)):
        if speaker.language == "en" and index % 4 == 0:
            yield replace(speaker, takes=1, others=0)
        elif speaker.language in {"fr", "ar"}:
            yield replace(speaker, takes=6, others=0)


class Voices:
    def __init__(self, folder: Path) -> None:
        self._folder, self._name, self._engine = folder, "", None

    def say(self, speaker: Speaker, text: str, speed: float) -> np.ndarray:
        if speaker.voice != self._name:
            self._name, self._engine = speaker.voice, self._open(speaker.voice)
        options = sherpa_onnx.GenerationConfig()
        options.sid, options.speed = speaker.id, speed
        if speaker.voice == "supertonic":
            options.num_steps, options.extra = 5, {"lang": speaker.language}
        found = self._engine.generate(text, options)
        sound = np.asarray(found.samples, np.float32)
        # A voice that cannot read a text gives nothing back, and that take is left out.
        if found.sample_rate <= 0 or len(sound) < found.sample_rate // 5:
            return np.zeros(0, np.float32)
        if found.sample_rate != RATE:
            shared = int(np.gcd(found.sample_rate, RATE))
            sound = resample_poly(sound, RATE // shared, found.sample_rate // shared).astype(np.float32)
        return _trimmed(sound / max(1e-3, float(np.abs(sound).max())) * 0.7)

    def _open(self, name: str) -> sherpa_onnx.OfflineTts:
        folder, model = self._folder / name, sherpa_onnx.OfflineTtsModelConfig(num_threads=1)
        if name == "supertonic":
            model.supertonic = _supertonic(folder)
        elif name.startswith("kokoro"):
            model.kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(folder / "model.int8.onnx"),
                voices=str(folder / "voices.bin"),
                tokens=str(folder / "tokens.txt"),
                data_dir=str(folder / "espeak-ng-data"),
                lexicon=str(folder / "lexicon-us-en.txt"),
            )
        else:
            data = folder / "espeak-ng-data"
            model.vits = sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(next(folder.glob("*.onnx"))),
                tokens=str(folder / "tokens.txt"),
                data_dir=str(data) if data.is_dir() else "",
                noise_scale=0.75,
                noise_scale_w=0.9,
            )
        return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=model))


def _supertonic(folder: Path) -> "sherpa_onnx.OfflineTtsSupertonicModelConfig":
    def path(name: str) -> str:
        return str(next(folder.rglob(name)))

    return sherpa_onnx.OfflineTtsSupertonicModelConfig(
        duration_predictor=path("duration_predictor*.onnx"),
        text_encoder=path("text_encoder*.onnx"),
        vector_estimator=path("vector_estimator*.onnx"),
        vocoder=path("vocoder*.onnx"),
        tts_json=path("tts.json"),
        unicode_indexer=path("unicode_indexer.bin"),
        voice_style=path("voice.bin"),
    )


def _trimmed(sound: np.ndarray) -> np.ndarray:
    """Without the silence around it: where a phrase ends decides what the detector learns from it."""
    loud = np.flatnonzero(np.convolve(np.abs(sound), np.ones(320) / 320, "same") > 0.012)
    return sound[max(0, loud[0] - 320) : loud[-1] + 320] if len(loud) else sound[:0]


def main(voices: Path, target: Path, part: int, parts: int, detector: str) -> None:
    chance, engine = random.Random(part), Voices(voices)
    talking = {"wake": speakers, "fi9": for_darija, "over": over_nexus}[detector](voices)
    names = OVER if detector == "over" else DETECTORS[detector]
    near = NEAR.get(detector, OTHERS)
    rows, sounds = [], []
    # A voice that was not downloaded is left out, and the rest still speak.
    everyone = sorted((one for one in talking if (voices / one.voice).is_dir()), key=lambda speaker: speaker.voice)
    for index, speaker in enumerate(everyone):
        if index % parts != part:
            continue
        ways = CALLS[speaker.language] | SHORT.get(speaker.language, {})
        said = [(name, chance.choice(ways[name])) for name in names for _ in range(speaker.takes)]
        others = near.get(speaker.language, [])
        said += [("", text) for text in chance.sample(others, round(len(others) * speaker.others))]
        for name, text in said:
            sound = engine.say(speaker, text, chance.uniform(0.8, 1.3))
            if len(sound):
                rows.append({**speaker.__dict__, "phrase": name, "text": text})
                sounds.append((sound * 32767).astype(np.int16))
        if index % 100 < parts:
            print(index, len(everyone), speaker.voice, len(rows), flush=True)
    target.mkdir(parents=True, exist_ok=True)
    ends = np.cumsum([len(sound) for sound in sounds])
    np.savez(target / f"voices-{part}.npz", sound=np.concatenate(sounds), ends=ends)
    (target / f"voices-{part}.json").write_text(json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    part, parts = (int(number) for number in (sys.argv[3] if len(sys.argv) > 3 else "0/1").split("/"))
    main(Path(sys.argv[1]), Path(sys.argv[2]), part, parts, sys.argv[4] if len(sys.argv) > 4 else "wake")
