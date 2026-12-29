"""Fetches everything the wake-phrase detector is trained and tested with, into one folder.

    python gather.py <folder> [voices speech talk sounds music television hands rooms devices more last]

It leaves these folders there, or only those that were named:

    voices/       the voices that say the phrases (speak.py), from one release of sherpa-onnx, and one of Hugging Face
    people/       ordinary speech that holds no wake phrase, to train with   (LibriSpeech dev-clean)
    people-test/  the same, from other people, to test with                  (LibriSpeech test-clean)
    talk/         people who speak French, Arabic and English, to train with (FLEURS dev and train)
    talk-test/    the same, from other people, to test with                  (FLEURS test)
    darija-test/  Moroccans who mix in French and English, to test with      (DarijaCS-ASR-Eval)
    noise/        sounds of a home and a street, to train with               (ESC-50, folds 1 to 4)
    noise-test/   the same, from other recordings, to test with              (ESC-50, fold 5)
    music/        ten kinds of music, to train with                          (GTZAN, seven recordings of eight)
    music-test/   the same, from other recordings, to test with              (GTZAN, every eighth recording)
    television/   people talking over music, as a television does, to train with
    television-test/  the same, from the people and the music kept for testing
    hands/dev     claps by several hundred people, and what only sounds as sudden: knocks, clicks, slams, drums
    hands/eval    the same, from other recordings, to test with              (both from FSD50K)
    rooms/        what real rooms do to a sound                              (RIRS and NOISES, openslr 28)
    devices/      what real computers and telephones play, and what their own microphones hear of it, to train with
    devices-dev/  the same, from other devices, to choose with
    devices-test/ the same, from other devices again, to test with           (all three from the AEC Challenge)
    more-test/    another day of people, music and television, a day and a half long
    last-test/    a third one, as long, to look at once when everything has been chosen

About 24 GB in all. What cannot be had is said and left out: speak.py skips a voice that is not there.
It needs `git`, `ffmpeg`, `huggingface_hub`, `soundfile`, `scipy`, `pyarrow` and `onnx`. Nothing of this is part of NEXUS: only the small
detectors that come out of train.py and apart.py are.
"""

import csv
import io
import json
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor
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
    "vits-piper-fr_FR-gilles-low",
    "vits-piper-fr_FR-miro-high",
    "vits-piper-ar_JO-kareem-medium",
    "vits-piper-ar_JO-SA_dii-high",
    "vits-piper-ar_JO-SA_miro-high",
    "vits-piper-ar_JO-SA_miro_V2-high",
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
    "vits-piper-fa_IR-ganji-medium",
    "kokoro-int8-multi-lang-v1_0",
]
VOICE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{}.tar.bz2"
SUPERTONIC = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
# A Moroccan voice, for the phrase in Darija. CC BY 4.0: DODa by AtlasIA, Jip7e and maromoya.
MOROCCAN, SPOKEN_BY = "vits-piper-ary_MA-darija-medium", ("maromoya/piper-darija", "ary_MA-darija_m1-medium-v2.onnx")
SPEECH = "https://www.openslr.org/resources/12/{}.tar.gz"
# FLEURS, CC BY 4.0: sentences read aloud by many people, in the languages NEXUS hears most.
TALK = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/{}/audio/{}.tar.gz"
DARIJA = "Morocco-MITNRA-Labs/DarijaCS-asr-eval"  # CC BY 4.0, most of it as a telephone makes it
# Two more days of recordings: books read aloud in English and in French (CC BY 4.0), Moroccans (Apache-2.0), and music of
# the Free Music Archive (CC, each piece its own). The last one is for the end, when everything has been chosen.
BOOKS, MOROCCANS = "facebook/multilingual_librispeech", "adiren7/darija_speech_to_text"
SONGS = "benjamin-paine/free-music-archive-small"
MORE = {
    "more-test": {
        "english": "test-other",
        "french": (BOOKS, "french/test-*.parquet"),
        "darija": (MOROCCANS, "data/validation-*.parquet"),
        "music": (SONGS, "data/train-00000-of-00015.parquet"),
    },
    "last-test": {
        "english": "dev-other",
        "french": (BOOKS, "french/dev-*.parquet"),
        "darija": (MOROCCANS, "data/train-00000-of-00003.parquet"),
        "music": (SONGS, "data/train-00001-of-00015.parquet"),
    },
}
SOUNDS = "https://github.com/karolpiczak/ESC-50/archive/master.zip"
MUSIC = ("marsyas/gtzan", "data/genres.tar.gz")
ROOMS = "https://www.openslr.org/resources/28/rirs_noises.zip"
DEVICES = "microsoft/AEC-Challenge"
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
    """A file from its address. A server that is busy is asked again, later and later."""
    for wait in (30, 60, 120, 240, 480, 0):
        if packed.exists():
            return packed
        packed.parent.mkdir(parents=True, exist_ok=True)
        try:
            partial = packed.with_name(packed.name + ".part")
            with urllib.request.urlopen(url, timeout=120) as answer, partial.open("wb") as file:  # noqa: S310  the addresses are the constants above
                shutil.copyfileobj(answer, file, 1 << 20)
            partial.rename(packed)
        except OSError as error:
            print("MISSING" if not wait else f"again in {wait} s", url, error, flush=True)
            time.sleep(wait)
    return None


def voices(root: Path) -> None:
    for name, folder in (*((name, name) for name in VOICES), (SUPERTONIC, "supertonic")):
        target, packed = root / "voices" / folder, root / "packed" / f"{name}.tar.bz2"
        if target.is_dir() or not fetched(VOICE.format(name), packed):
            continue
        with tarfile.open(packed) as archive:
            archive.extractall(target.with_name(f"{folder}.new"), filter="data")
        # An archive holds one folder with the name of the voice.
        (target.with_name(f"{folder}.new") / name).rename(target)
        target.with_name(f"{folder}.new").rmdir()
        packed.unlink()
        print("voice", folder, flush=True)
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
        books(corpus, root / folder, root / "packed")


def books(corpus: str, target: Path, packed: Path) -> None:
    """A part of LibriSpeech: people who read books aloud."""
    if target.is_dir() or not (file_ := fetched(SPEECH.format(corpus), packed / f"{corpus}.tar.gz")):
        return
    count = 0
    with tarfile.open(file_) as archive:
        for member in archive:
            if member.name.endswith(".flac") and (file := archive.extractfile(member)):
                sound, rate = soundfile.read(io.BytesIO(file.read()), dtype="float32")
                write(target / f"{Path(member.name).stem}.wav", sound, rate)
                count += 1
    print(target.name, count, "recordings", flush=True)


def talk(root: Path) -> None:
    test, learn = [("test", "talk-test", 9999)], [("dev", "talk", 9999), ("train", "talk", 1200)]
    for language, parts in {"fr_fr": test + learn, "ar_eg": test + learn, "en_us": learn}.items():
        for part, folder, most in parts:
            target = root / folder / language / part
            if target.is_dir() or not (packed := fetched(TALK.format(language, part), root / "packed" / f"{language}-{part}.tar.gz")):
                continue
            count = 0
            with tarfile.open(packed) as archive:
                for member in archive:
                    if member.name.endswith(".wav") and count < most and (file := archive.extractfile(member)):
                        write(target / Path(member.name).name, *soundfile.read(io.BytesIO(file.read()), dtype="float32"))
                        count += 1
            print(folder, language, part, count, "recordings", flush=True)
    if not (root / "darija-test").is_dir():
        table(DARIJA, "*.parquet", root / "darija-test", root / "packed" / "darija")


def table(name: str, files: str, target: Path, packed: Path) -> None:
    """Recordings kept in the rows of a table."""
    import pyarrow.parquet

    try:
        folder = Path(snapshot_download(name, repo_type="dataset", local_dir=packed, allow_patterns=files))
    except (OSError, ValueError, RuntimeError) as error:
        print("MISSING", name, type(error).__name__, str(error)[:120], flush=True)
        return
    count = 0
    for path in sorted(folder.rglob("*.parquet")):
        for batch in pyarrow.parquet.ParquetFile(path).iter_batches(batch_size=64, columns=["audio"]):
            for row in batch.to_pylist():
                with tempfile.NamedTemporaryFile() as kept:
                    kept.write(row["audio"]["bytes"])
                    kept.flush()
                    ask = ["ffmpeg", "-v", "error", "-i", kept.name, "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
                    sound = np.frombuffer(subprocess.run(ask, capture_output=True, check=True).stdout, np.float32)
                write(target / f"{count:04d}.wav", sound, RATE)
                count += 1
    print(target.name, count, "recordings", flush=True)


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
    # What it learns from speaks three languages.
    over_music([root / "people", root / "talk"], root / "music", root / "television", 720)
    over_music([root / "people-test"], root / "music-test", root / "television-test", 60)


def over_music(people: list[Path], songs: Path, target: Path, count: int) -> None:
    """People talking over music: as loud as it, and twice as loud as it. Half a minute each, one after the other."""
    said = [path for folder in people for path in sorted(folder.rglob("*.wav"))]
    played = sorted(songs.glob("*.wav"))
    if target.is_dir() or not said or not played:
        return
    chance = np.random.default_rng(13)
    for index in range(count):
        talk: list[np.ndarray] = []
        while sum(map(len, talk)) < RATE * 30:
            sound, _ = soundfile.read(said[chance.integers(len(said))], dtype="float32")
            talk.append(sound)
        spoken = np.concatenate(talk)[: RATE * 30]
        under, _ = soundfile.read(played[chance.integers(len(played))], dtype="float32")
        under = np.resize(under, len(spoken))
        level = float(np.sqrt((spoken**2).mean()) / max(1e-5, np.sqrt((under**2).mean()))) * (1.0 if index % 2 else 0.5)
        mixed = spoken + under * level
        write(target / f"{index:04d}.wav", mixed / max(1.0, float(np.abs(mixed).max())), RATE)
    print(target.name, count, "recordings", flush=True)


def more(root: Path, day: str = "more-test") -> None:
    for folder, place in MORE[day].items():
        if isinstance(place, str):
            books(place, root / day / folder, root / "packed")
        elif not (root / day / folder).is_dir():
            table(*place, root / day / folder, root / "packed" / day / folder)
    people = [root / day / name for name in ("english", "french", "darija")]
    over_music(people, root / day / "music", root / day / "television", 360)


def last(root: Path) -> None:
    more(root, "last-test")


def rooms(root: Path) -> None:
    if (root / "rooms").is_dir() or not (packed := fetched(ROOMS, root / "packed" / "rirs_noises.zip")):
        return
    (root / "rooms").mkdir()
    with zipfile.ZipFile(packed) as archive:
        for name in archive.namelist():
            if "/real_rirs_isotropic_noises/" in name and name.endswith(".wav") and "noise" not in Path(name).name:
                (root / "rooms" / Path(name).name).write_bytes(archive.read(name))
    print("rooms", len(list((root / "rooms").iterdir())), "responses", flush=True)


def devices(root: Path) -> None:
    """Each is a pair: `…_lpb.wav` was played, and `…_mic.wav` was heard. In some a person speaks as well."""
    listed = root / "packed" / "devices"
    if not listed.is_dir():
        # The recordings are not in the repository itself. Its list of files is, and that is all that is cloned.
        address = f"https://github.com/{DEVICES}"
        subprocess.run(["git", "clone", "-q", "--depth=1", "--filter=blob:none", "--no-checkout", address, listed], check=True)
    ask = ["git", "-C", str(listed), "ls-tree", "-r", "--name-only", "HEAD", "datasets"]
    names = subprocess.run(ask, capture_output=True, text=True, check=True).stdout.split("\n")
    there, chance = set(names), random.Random(1)
    wanted: list[tuple[str, Path]] = []
    for target, folder in (("devices-dev", "test_set_interspeech2021"), ("devices-test", "blind_test_set_interspeech2021")):
        wanted += [(name, root / target / Path(name).name) for name in names if f"/{folder}/" in name and name.endswith(".wav")]
    kept = {Path(name).name[:22] for name, _ in wanted}
    for kind, most in (("farend_singletalk", 3300), ("farend_singletalk_with_movement", 1700), ("nearend_singletalk", 1200)):
        some = [
            name
            for name in names
            if name.startswith(("datasets/real/", "datasets/real_doubled/")) and name.endswith(f"_{kind}_mic.wav")
            and Path(name).name[:22] not in kept
        ]
        chance.shuffle(some)
        for name in some[:most]:
            pair = [name, name.replace("_mic.wav", "_lpb.wav")]
            wanted += [(one, root / "devices" / Path(one).name) for one in pair if one in there and (one == name or kind[0] == "f")]

    def get(one: tuple[str, Path]) -> bool:
        name, target = one
        if target.exists():
            return True
        target.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(4):
            try:
                with urllib.request.urlopen(f"https://media.githubusercontent.com/media/{DEVICES}/main/{name}") as answer:  # noqa: S310
                    target.write_bytes(answer.read())
                return True
            except OSError as error:
                problem = error
        print("MISSING", name, problem, flush=True)
        return False

    with ThreadPoolExecutor(8) as pool:
        print("devices", sum(pool.map(get, wanted)), "recordings", flush=True)


if __name__ == "__main__":
    all_ = (voices, speech, talk, sounds, music, television, hands, rooms, devices, more, last)
    for step in all_:
        if len(sys.argv) < 3 or step.__name__ in sys.argv[2:]:
            step(Path(sys.argv[1]))
