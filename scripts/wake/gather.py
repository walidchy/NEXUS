"""Fetches everything the wake-phrase detector is trained and tested with, into one folder.

    python gather.py <folder>

It leaves ten folders there:

    voices/       the voices that say the phrases (speak.py), from Hugging Face and one release of sherpa-onnx
    people/       ordinary speech that holds no wake phrase, to train with   (LibriSpeech dev-clean)
    people-test/  the same, from other people, to test with                  (LibriSpeech test-clean)
    noise/        sounds of a home and a street, to train with               (ESC-50, folds 1 to 4)
    noise-test/   the same, from other recordings, to test with              (ESC-50, fold 5)
    music/        ten kinds of music, to train with                          (GTZAN, seven recordings of eight)
    music-test/   the same, from other recordings, to test with              (GTZAN, every eighth recording)
    television/   people talking over music, as a television does, to train with
    television-test/  the same, from the people and the music kept for testing
    hands/dev     claps by several hundred people, and what only sounds as sudden: knocks, clicks, slams, drums
    hands/eval    the same, from other recordings, to test with              (both from FSD50K)

About 9 GB in all. What cannot be had is said and left out: speak.py skips a voice that is not there.
It needs `huggingface_hub`, `soundfile`, `scipy` and `onnx`. Nothing of this is part of NEXUS: only the small
detector that comes out of train.py is.
"""

import csv
import io
import json
import sys
import tarfile
import urllib.request
import wave
import zipfile
from pathlib import Path

import numpy as np
import soundfile
from huggingface_hub import hf_hub_download, snapshot_download
from scipy.signal import resample_poly

RATE = 16000
VOICES = [
    "vits-piper-en_US-libritts_r-medium",
    "vits-piper-en_GB-vctk-medium",
    "vits-piper-en_US-l2arctic-medium",
    "vits-piper-en_US-arctic-medium",
    "vits-piper-en_GB-semaine-medium",
    "vits-piper-fr_FR-siwis-medium",
    "vits-coqui-fr-css10",
    "vits-piper-fr_FR-tom-medium",
    "vits-piper-fr_FR-upmc-medium",
    "vits-piper-ar_JO-kareem-medium",
    "vits-piper-es_ES-sharvard-medium",
    "vits-piper-es_MX-claude-high",
    "vits-piper-it_IT-paola-medium",
    "vits-piper-it_IT-riccardo-x_low",
    "vits-piper-pt_BR-faber-medium",
    "vits-piper-tr_TR-dfki-medium",
    "vits-piper-ro_RO-mihai-medium",
    "vits-piper-ca_ES-upc_ona-medium",
    "vits-piper-de_DE-thorsten_emotional-medium",
    "vits-piper-hi_IN-pratham-medium",
    "vits-piper-fa_IR-amir-medium",
    "kokoro-int8-multi-lang-v1_0",
]
SUPERTONIC = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2"
# A Moroccan voice, for the phrase in Darija. CC BY 4.0: DODa by AtlasIA, Jip7e and maromoya.
MOROCCAN, SPOKEN_BY = "vits-piper-ary_MA-darija-medium", ("maromoya/piper-darija", "ary_MA-darija_m1-medium-v2.onnx")
SPEECH = "https://www.openslr.org/resources/12/{}.tar.gz"
SOUNDS = "https://github.com/karolpiczak/ESC-50/archive/master.zip"
MUSIC = ("marsyas/gtzan", "data/genres.tar.gz")
HANDS = "Fhrozen/FSD50k"
# Every recording of FSD50K has a licence of its own. Only what may be used by anybody, with credit at most, is taken.
FREE = ("publicdomain/zero", "licenses/by/")
KNOCKS = [
    "Finger_snapping", "Knock", "Tap", "Slam", "Typing", "Computer_keyboard", "Dishes_and_pots_and_pans",
    "Coin_(dropping)", "Snare_drum", "Cough", "Thump_and_thud", "Crack", "Hammer", "Door", "Drum",
    "Cutlery_and_silverware", "Walk_and_footsteps", "Tick", "Sneeze", "Speech", "Laughter", "Drawer_open_or_close",
    "Cupboard_open_or_close", "Keys_jangling", "Writing", "Scratching_(performance_technique)", "Camera",
    "Mechanical_fan", "Bark", "Percussion",
]


def write(path: Path, sound: np.ndarray, rate: int) -> None:
    """One channel, 16 kHz, 16 bits: what hear.py reads."""
    if sound.ndim > 1:
        sound = sound.mean(axis=1)
    if rate != RATE:
        shared = int(np.gcd(rate, RATE))
        sound = resample_poly(sound, RATE // shared, rate // shared)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())


def fetched(url: str, packed: Path) -> Path | None:
    if not packed.exists():
        packed.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(url, packed)  # noqa: S310  the addresses are the constants above
        except OSError as error:
            print("MISSING", url, error, flush=True)
            return None
    return packed


def voices(root: Path) -> None:
    for name in VOICES:
        target = root / "voices" / name
        if (target / "tokens.txt").exists():
            continue
        try:
            snapshot_download(f"csukuangfj/{name}", local_dir=target, max_workers=4)
            print("voice", name, flush=True)
        except (
            OSError,
            ValueError,
            RuntimeError,
        ) as error:  # not there any more, or no way out to it
            print("MISSING", name, type(error).__name__, str(error)[:120], flush=True)
    target = root / "voices" / "supertonic"
    if not target.is_dir() and (packed := fetched(SUPERTONIC, root / "packed" / "supertonic.tar.bz2")):
        target.mkdir(parents=True)
        with tarfile.open(packed) as archive:
            archive.extractall(target, filter="data")
        print("voice supertonic", flush=True)
    if not (root / "voices" / MOROCCAN / "tokens.txt").exists():
        moroccan(root / "voices" / MOROCCAN, root / "voices" / "vits-piper-ar_JO-kareem-medium" / "espeak-ng-data")


def moroccan(target: Path, sounds: Path) -> None:
    """The one voice that nobody has packed for sherpa-onnx yet: its signs in a file, and what it is in the model."""
    import onnx

    repository, name = SPOKEN_BY
    try:
        for file in (name, f"{name}.json"):
            hf_hub_download(repository, file, local_dir=target)
    except (OSError, ValueError, RuntimeError) as error:
        print("MISSING", MOROCCAN, type(error).__name__, str(error)[:120], flush=True)
        return
    config, model = json.loads((target / f"{name}.json").read_text()), onnx.load(target / name)
    about = {
        "model_type": "vits", "comment": "piper", "language": "Arabic", "voice": config["espeak"]["voice"],
        "has_espeak": 1, "n_speakers": config["num_speakers"], "sample_rate": config["audio"]["sample_rate"],
    }
    onnx.helper.set_model_props(model, {key: str(value) for key, value in about.items()})
    onnx.save(model, target / name)
    signs = [f"{sign} {ids[0]}\n" for sign, ids in config["phoneme_id_map"].items() if len(sign) == 1]
    (target / "tokens.txt").write_text("".join(signs), encoding="utf-8")
    (target / "espeak-ng-data").symlink_to(sounds.resolve(), target_is_directory=True)
    print("voice", MOROCCAN, flush=True)


def speech(root: Path) -> None:
    for corpus, folder in (("dev-clean", "people"), ("test-clean", "people-test")):
        if (root / folder).is_dir() or not (
            packed := fetched(SPEECH.format(corpus), root / "packed" / f"{corpus}.tar.gz")
        ):
            continue
        count = 0
        with tarfile.open(packed) as archive:
            for member in archive:
                if member.name.endswith(".flac") and (file := archive.extractfile(member)):
                    sound, rate = soundfile.read(io.BytesIO(file.read()), dtype="float32")
                    write(root / folder / f"{Path(member.name).stem}.wav", sound, rate)
                    count += 1
        print(folder, count, "recordings", flush=True)


def sounds(root: Path) -> None:
    if (root / "noise").is_dir() or not (packed := fetched(SOUNDS, root / "packed" / "esc50.zip")):
        return
    count = 0
    with zipfile.ZipFile(packed) as archive:
        for name in archive.namelist():
            if name.endswith(".wav") and "/audio/" in name:
                # The first number of a name is its fold. The last fold is never trained with.
                fold = Path(name).name.split("-")[0]
                sound, rate = soundfile.read(io.BytesIO(archive.read(name)), dtype="float32")
                write(
                    root / ("noise-test" if fold == "5" else "noise") / Path(name).name,
                    sound,
                    rate,
                )
                count += 1
    print("noise", count, "recordings", flush=True)


def music(root: Path) -> None:
    if (root / "music").is_dir():
        return
    packed = root / "packed" / "genres.tar.gz"
    if not packed.exists():
        try:
            fetched_to = hf_hub_download(MUSIC[0], MUSIC[1], repo_type="dataset", local_dir=root / "packed" / "gtzan")
        except (OSError, ValueError, RuntimeError) as error:
            print("MISSING", MUSIC[0], type(error).__name__, str(error)[:120], flush=True)
            return
        packed = Path(fetched_to)
    count = 0
    with tarfile.open(packed) as archive:
        for member in archive:
            name = Path(member.name).name
            # A Mac left files beside the recordings that only look like them. One recording is known to be broken.
            if not name.endswith(".wav") or name.startswith(".") or not (file := archive.extractfile(member)):
                continue
            try:
                sound, rate = soundfile.read(io.BytesIO(file.read()), dtype="float32")
            except soundfile.LibsndfileError:
                continue
            # Every eighth recording of each kind is never trained with.
            write(root / ("music-test" if int(name.split(".")[-2]) % 8 == 0 else "music") / name, sound, rate)
            count += 1
    print("music", count, "recordings", flush=True)


def hands(root: Path) -> None:
    """Claps, and what is as sudden as a clap. Told apart by the labels people gave them."""

    def one(name: str) -> Path:
        return Path(hf_hub_download(HANDS, name, repo_type="dataset", local_dir=root / "packed" / "fsd50k"))

    for part, most, crowds in (("dev", 26, 40), ("eval", 9, 15)):
        if (root / "hands" / part).is_dir():
            continue
        try:
            known = json.loads(one(f"metadata/{part}_clips_info_FSD50K.json").read_text(encoding="utf-8"))
            with one(f"labels/{part}.csv").open(encoding="utf-8") as table:
                labels = {row["fname"]: set(row["labels"].split(",")) for row in csv.DictReader(table)}
        except (OSError, ValueError, RuntimeError) as error:
            print("MISSING", HANDS, type(error).__name__, str(error)[:120], flush=True)
            return
        free = {clip: said for clip, said in labels.items() if any(word in known[clip]["license"] for word in FREE)}
        chance = np.random.default_rng(5)
        wanted = {
            "clap": [clip for clip, said in free.items() if "Clapping" in said and not said & {"Applause", "Cheering", "Crowd"}],
            "applause": [clip for clip, said in free.items() if "Applause" in said],
            **{kind: [clip for clip, said in free.items() if kind in said and "Clapping" not in said] for kind in KNOCKS},
        }
        count = 0
        for kind, clips in wanted.items():
            some = min(len(clips), crowds if kind == "applause" else most)
            clips = clips if kind == "clap" else [str(clip) for clip in chance.choice(clips, some, replace=False)]
            for clip in clips:
                sound, rate = soundfile.read(one(f"clips/{part}/{clip}.wav"), dtype="float32")
                write(root / "hands" / part / kind / f"{clip}.wav", sound, rate)
                count += 1
        print("hands", part, count, "recordings", flush=True)


def television(root: Path) -> None:
    """People talking over music: as loud as it, and twice as loud as it. Half a minute each."""
    for people, songs, target, count in (
        ("people", "music", "television", 240),
        ("people-test", "music-test", "television-test", 60),
    ):
        said, played = sorted((root / people).glob("*.wav")), sorted((root / songs).glob("*.wav"))
        if (root / target).is_dir() or not said or not played:
            continue
        chance = np.random.default_rng(13)
        for index in range(count):
            talk: list[np.ndarray] = []
            while sum(map(len, talk)) < RATE * 30:
                sound, _ = soundfile.read(said[chance.integers(len(said))], dtype="float32")
                talk.append(sound)
            spoken = np.concatenate(talk)[: RATE * 30]
            under, _ = soundfile.read(played[chance.integers(len(played))], dtype="float32")
            under = np.resize(under, len(spoken))
            level = float(np.sqrt((spoken**2).mean()) / max(1e-5, np.sqrt((under**2).mean()))) * (
                1.0 if index % 2 else 0.5
            )
            mixed = spoken + under * level
            write(root / target / f"{index:04d}.wav", mixed / max(1.0, float(np.abs(mixed).max())), RATE)
        print(target, count, "recordings", flush=True)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    voices(folder)
    speech(folder)
    sounds(folder)
    music(folder)
    television(folder)
    hands(folder)
