"""Optional parts, downloaded only when the user asks. Each file is checked against a known digest."""

import asyncio
import contextlib
import hashlib
import platform
import shutil
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

from nexus.application.bus import Bus

_LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b12939/"
_SPEECH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
_HUB = "https://huggingface.co/unsloth/"
# One commit on Hugging Face, which never changes. The archive on GitHub was replaced in place one day, under
# the same name, and from then on every NEXUS refused it: its digest was no longer the one written here.
_PARAKEET = (
    "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/"
    "1b9656b62082e659d631466eedad15e7fa75b2e0/"
)
_KOKORO = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231/"
_ENGLISH_WORDS = (
    "https://huggingface.co/csukuangfj/kokoro-int8-multi-lang-v1_0/resolve/d384ef19c482b7ada4a247f3441a652c9c3a7c87/"
)
_FIHRIA = "https://huggingface.co/fihriaLab/fihrIA-ASR-0.6B-GGUF/resolve/9214202587e33a5d26772567df96ab529b5e5343/"
_VOICES = "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/7829dca2f727a909e19d85983779c16db91a8f98/"


@dataclass(frozen=True, slots=True)
class File:
    """One file of a part that is a folder of files."""

    name: str
    sha256: str
    bytes: int


@dataclass(frozen=True, slots=True)
class Part:
    """One file from a fixed address. `folder` is where it lives under the models folder."""

    id: str
    url: str
    sha256: str
    bytes: int
    folder: str
    # An archive is unpacked. `keep` drops files that are not needed.
    unpack: bool = False
    drop: tuple[str, ...] = ()
    # A folder of files, each fetched from `url` + its name and each with its own digest.
    files: tuple[File, ...] = ()

    @property
    def is_folder(self) -> bool:
        return self.unpack or bool(self.files)


@dataclass(frozen=True, slots=True)
class Pack:
    """What the user sees: a choice with a size and a licence."""

    id: str
    kind: Literal["mind", "ears", "voice"]
    name: str
    detail: str
    licence: str
    parts: tuple[str, ...]
    old: bool = False
    """From an earlier NEXUS. Whoever has it keeps it until they take the better one, and nobody else is shown it."""


def _engine() -> Part | None:
    machine = platform.machine().lower()
    if sys.platform == "win32" and machine in {"amd64", "x86_64"}:
        return Part(
            "engine",
            _LLAMA + "llama-b12939-bin-win-cpu-x64.zip",
            "68a6b1fa1c3ed2ee6e0944fb2b377b6f751c6f6942d45d12ba186773332978be",
            25586205,
            "engine",
            unpack=True,
        )
    if sys.platform == "linux" and machine in {"amd64", "x86_64"}:
        return Part(
            "engine",
            _LLAMA + "llama-b12939-bin-ubuntu-x64.tar.gz",
            "eebe8be35ecdb31d4c34ee1c80bcc3e8b197c5373874a37818e170d60679cdd6",
            23748482,
            "engine",
            unpack=True,
        )
    if sys.platform == "darwin" and machine == "arm64":
        return Part(
            "engine",
            _LLAMA + "llama-b12939-bin-macos-arm64.tar.gz",
            "040040768b96fb282c6529b8df45d4b09e63bfb94e895d550c2ef1bf3143a917",
            17064534,
            "engine",
            unpack=True,
        )
    return None


_PARTS = [
    Part(
        "gemma-e2b",
        _HUB
        + "gemma-4-E2B-it-qat-GGUF/resolve/66a399f68ddd113b06dff02fca9523e55465d11d/gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf",
        "e531007218dfab990486a5de7676a6932d6ea8dea233d1f698d7c21cf8a16889",
        2620370976,
        "mind",
    ),
    Part(
        "gemma-e4b",
        _HUB
        + "gemma-4-E4B-it-qat-GGUF/resolve/8c5a9e4fd5482e2be20fe0bf013b4c262a8f4265/gemma-4-E4B-it-qat-UD-Q4_K_XL.gguf",
        "df0fd4ee07072c607c29a0a1cb4f98918426cca12f45a2776bdd6ee6d09a4de3",
        4215695776,
        "mind",
    ),
    Part(
        "qwen-0.8b",
        _HUB + "Qwen3.5-0.8B-GGUF/resolve/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0/Qwen3.5-0.8B-Q4_K_M.gguf",
        "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517",
        532517120,
        "mind",
    ),
    Part(
        "qwen-2b",
        _HUB + "Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae/Qwen3.5-2B-Q4_K_M.gguf",
        "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
        1280835840,
        "mind",
    ),
    Part(
        "qwen-4b",
        _HUB + "Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf",
        "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
        2741000000,
        "mind",
    ),
    Part(
        "qwen-9b",
        _HUB + "Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q4_K_M.gguf",
        "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8",
        5680522464,
        "mind",
    ),
    Part(
        "parakeet",
        _PARAKEET,
        "",
        671607391,
        "ears",
        files=(
            File("encoder.int8.onnx", "75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f", 653312901),
            File("decoder.int8.onnx", "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5", 11845274),
            File("joiner.int8.onnx", "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98", 6355277),
            File("tokens.txt", "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d", 93939),
        ),
    ),
    Part(
        "fihria",
        _FIHRIA,
        "",
        720682240,
        "ears",
        files=(
            File(
                "fihria-asr-0.6b-Q4_K_M.gguf",
                "1d73087f5eb6089dd232dcd4e5678871ea1344529b462e76b9d206c1f38b2e8d",
                342106720,
            ),
            File(
                "mmproj-fihria-asr-0.6b-BF16.gguf",
                "2391de296c0ae41d578a3eb9f946e81c245ea52043d9edbb0cb1075e5095ef35",
                378575520,
            ),
        ),
    ),
    Part(
        "silero-vad",
        _SPEECH + "asr-models/silero_vad.onnx",
        "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
        643854,
        "ears",
    ),
    Part(
        "voice-print",
        _VOICES + "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
        "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b",
        28281165,
        "ears",
    ),
    Part(
        "supertonic",
        _SPEECH + "tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2",
        "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427",
        128774318,
        "voice",
        unpack=True,
    ),
    Part(
        "george",
        _KOKORO,
        "",
        92886853,
        "voice",
        files=(
            File(
                "onnx/model_quantized.onnx",
                "fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478",
                92361116,
            ),
            File("voices/bm_george.bin", "c4b235a4c1f2cd3b939fed08b899ce9385638b763f7b73a59616c4fc9bd6c9bc", 522240),
            File("tokenizer.json", "77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34", 3497),
        ),
    ),
    Part(
        "english-words",
        _ENGLISH_WORDS,
        "",
        6366635,
        "voice",
        files=(File("lexicon-gb-en.txt", "c4cbb37316f62210dff52718a7afcaae24f50c032cc75ab47ae67b831d1049e7", 6366635),),
    ),
]
if _found := _engine():
    _PARTS.append(_found)
PARTS = {part.id: part for part in _PARTS}

PACKS = {
    pack.id: pack
    for pack in (
        Pack(
            "mind-quick",
            "mind",
            "Quick",
            "Gemma 4 E2B by Google. The fastest one, and as good at NEXUS's own tasks as the next larger one.",
            "Apache-2.0",
            ("engine", "gemma-e2b"),
        ),
        Pack(
            "mind-able",
            "mind",
            "Thorough",
            "Gemma 4 E4B by Google. Larger, and half as fast. Needs 12 GB of memory.",
            "Apache-2.0",
            ("engine", "gemma-e4b"),
        ),
        Pack(
            "mind-small",
            "mind",
            "Light",
            "Qwen 3.5 0.8B, from an earlier NEXUS. Too small to carry out tasks.",
            "Apache-2.0",
            ("engine", "qwen-0.8b"),
            old=True,
        ),
        Pack(
            "mind-medium",
            "mind",
            "Balanced",
            "Qwen 3.5 2B, from an earlier NEXUS. Simple tasks only.",
            "Apache-2.0",
            ("engine", "qwen-2b"),
            old=True,
        ),
        Pack(
            "mind-large",
            "mind",
            "Thorough, before 0.7",
            "Qwen 3.5 4B, from an earlier NEXUS. Able, and slow.",
            "Apache-2.0",
            ("engine", "qwen-4b"),
            old=True,
        ),
        Pack(
            "mind-deep",
            "mind",
            "Deep",
            "Qwen 3.5 9B. The most able one that runs on a laptop. Needs 24 GB of memory.",
            "Apache-2.0",
            ("engine", "qwen-9b"),
        ),
        Pack(
            "ears",
            "ears",
            "Hearing",
            "Parakeet 0.6B by NVIDIA. Understands English, French and 23 other European languages.",
            "CC BY 4.0",
            ("parakeet", "silero-vad"),
        ),
        Pack(
            "ears-darija",
            "ears",
            "Hearing for Darija",
            "fihrIA-ASR 0.6B. Understands Moroccan Darija, with French and English words in it.",
            "Apache-2.0",
            ("engine", "fihria", "silero-vad"),
        ),
        Pack(
            "print",
            "ears",
            "Your voice",
            "CAM++ by 3D-Speaker. Tells your voice from others, once you let NEXUS learn it. Not needed for anything else.",
            "Apache-2.0",
            ("voice-print",),
        ),
        Pack(
            "voice",
            "voice",
            "Speech",
            "Supertonic 3. Ten voices that speak English, French and Darija.",
            "OpenRAIL-M",
            ("supertonic",),
        ),
        Pack(
            "voice-george",
            "voice",
            "George",
            "A British man, for English: a voice of Kokoro 82M by hexgrad. The other languages stay with Speech.",
            "Apache-2.0",
            ("george", "english-words"),
        ),
    )
}


class DownloadState(BaseModel):
    pack: str
    state: Literal["absent", "downloading", "unpacking", "ready", "failed"]
    done: int = 0
    total: int = 0
    error: str | None = None


class Downloads:
    def __init__(self, folder: Path, bus: Bus, client: httpx.AsyncClient | None = None) -> None:
        self.folder, self._bus, self._client = folder, bus, client
        self._running: dict[str, asyncio.Task[None]] = {}
        self._states: dict[str, DownloadState] = {}

    # -- what is here -------------------------------------------------------------------------

    def path(self, part: str) -> Path:
        """The file or folder of a part, whether it is installed or not."""
        found = PARTS[part]
        return self.folder / found.folder / (found.id if found.is_folder else found.url.rsplit("/", 1)[1])

    def has(self, part: str) -> bool:
        return (
            part in PARTS and (self.path(part) / ".complete").is_file()
            if part in PARTS and PARTS[part].is_folder
            else part in PARTS and self.path(part).is_file()
        )

    def ready(self, pack: str) -> bool:
        return pack in PACKS and all(self.has(part) for part in PACKS[pack].parts)

    def listing(self) -> list[dict[str, object]]:
        rows = []
        for pack in PACKS.values():
            if any(part not in PARTS for part in pack.parts):
                continue  # this computer has no build of the engine
            missing = sum(PARTS[part].bytes for part in pack.parts if not self.has(part))
            if pack.old and missing:
                continue
            state = self._states.get(pack.id)
            if state is None or state.state == "ready":
                state = DownloadState(pack=pack.id, state="ready" if missing == 0 else "absent")
            rows.append(
                {
                    "id": pack.id,
                    "kind": pack.kind,
                    "name": pack.name,
                    "detail": pack.detail,
                    "licence": pack.licence,
                    "bytes": sum(PARTS[part].bytes for part in pack.parts),
                    "missing": missing,
                    **state.model_dump(exclude={"pack"}),
                }
            )
        return rows

    # -- getting it ---------------------------------------------------------------------------

    def start(self, pack: str) -> DownloadState:
        if pack not in PACKS or any(part not in PARTS for part in PACKS[pack].parts):
            raise KeyError(pack)
        if pack not in self._running or self._running[pack].done():
            self._states[pack] = DownloadState(pack=pack, state="downloading")
            self._running[pack] = asyncio.create_task(self._install(pack), name=f"download {pack}")
        return self._states[pack]

    async def fetch(self, pack: str) -> str | None:
        """Get a pack and wait for it. Returns what went wrong, or nothing."""
        if self.ready(pack):
            return None
        state = self.start(pack)
        await asyncio.wait({self._running[pack]})
        return None if self.ready(pack) else state.error or "The download was stopped."

    async def cancel(self, pack: str) -> None:
        task = self._running.pop(pack, None)
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._states.pop(pack, None)
        self._bus.publish("downloads.changed", {"pack": pack})

    async def remove(self, pack: str) -> None:
        """Delete what only this pack uses. The engine stays while another model needs it."""
        await self.cancel(pack)
        others = {part for other in PACKS.values() if other.id != pack and self.ready(other.id) for part in other.parts}
        for part in PACKS[pack].parts:
            if part not in others:
                path = self.path(part)
                await asyncio.to_thread(shutil.rmtree if path.is_dir() else _unlink, path)
        self._bus.publish("downloads.changed", {"pack": pack})

    async def _install(self, pack: str) -> None:
        state = self._states[pack]
        parts = [PARTS[part] for part in PACKS[pack].parts if not self.has(part)]
        state.total = sum(part.bytes for part in parts)
        try:
            free = shutil.disk_usage(self._existing_parent()).free
            if free < state.total * 2.2:
                raise OSError(f"Not enough space: {state.total * 2.2 / 1e9:.1f} GB are needed.")
            for part in parts:
                await self._get(part, state)
            state.state = "ready"
        except asyncio.CancelledError:
            raise
        except httpx.HTTPError:
            state.state, state.error = (
                "failed",
                "The download stopped. Check the connection and try again.",
            )
        except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
            state.state, state.error = "failed", str(error)
        self._bus.publish("downloads.progress", state)
        self._bus.publish("downloads.changed", {"pack": pack})

    def _existing_parent(self) -> Path:
        folder = self.folder
        while not folder.exists():
            folder = folder.parent
        return folder

    async def _get(self, part: Part, state: DownloadState) -> None:
        target = self.path(part.id)
        target.parent.mkdir(parents=True, exist_ok=True)
        base = state.done
        if part.files:
            # Into a folder beside the real one, so a failure never leaves half an installation, and what
            # arrived whole is not fetched twice.
            staging = target.with_name(target.name + ".new")
            staging.mkdir(parents=True, exist_ok=True)
            for file in part.files:
                kept = staging / file.name
                kept.parent.mkdir(parents=True, exist_ok=True)
                if not (kept.is_file() and await asyncio.to_thread(_digest, kept) == file.sha256):
                    partial = kept.with_name(kept.name + ".part")
                    await self._fetch(part.url + file.name, partial, file.sha256, state)
                    partial.replace(kept)
                base += file.bytes
                state.done = base
            (staging / ".complete").touch()
            await asyncio.to_thread(shutil.rmtree, target, True)
            staging.replace(target)
            return
        partial = target.with_name(target.name + ".part")
        await self._fetch(part.url, partial, part.sha256, state)
        if part.unpack:
            state.state = "unpacking"
            self._bus.publish("downloads.progress", state)
            await asyncio.to_thread(_unpack, partial, target, part)
            partial.unlink()
            state.state = "downloading"
        else:
            partial.replace(target)
        state.done = base + part.bytes

    async def _fetch(self, url: str, partial: Path, sha256: str, state: DownloadState) -> None:
        """One file into `partial`, continued where it stopped, and kept only if its digest is the expected one."""
        begun = partial.stat().st_size if partial.is_file() else 0
        client = self._client or httpx.AsyncClient(timeout=httpx.Timeout(60, connect=15), follow_redirects=True)
        base = state.done
        try:
            # A cut connection continues where it stopped.
            headers = {"Range": f"bytes={begun}-"} if begun else {}
            async with client.stream("GET", url, headers=headers) as answer:
                if answer.status_code == 416:
                    begun = 0
                    partial.unlink(missing_ok=True)
                    raise httpx.HTTPStatusError("restart", request=answer.request, response=answer)
                answer.raise_for_status()
                if answer.status_code != 206:
                    begun = 0
                state.done, shown = base + begun, 0.0
                with partial.open("ab" if begun else "wb") as file:
                    async for block in answer.aiter_bytes(1 << 18):
                        await asyncio.to_thread(file.write, block)
                        state.done += len(block)
                        if state.done - shown > state.total / 200:
                            shown = state.done
                            self._bus.publish("downloads.progress", state)
        finally:
            if self._client is None:
                await client.aclose()
        if await asyncio.to_thread(_digest, partial) != sha256:
            partial.unlink(missing_ok=True)
            raise ValueError("The file is not the expected one, so it was removed.")


def _unlink(path: Path) -> None:
    path.unlink(missing_ok=True)


def _digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _unpack(archive: Path, target: Path, part: Part) -> None:
    """Into a temporary folder first, so a failure never leaves half an installation."""
    staging = target.with_name(target.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    if part.url.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for name in bundle.namelist():
                if not (staging / name).resolve().is_relative_to(staging.resolve()):
                    raise ValueError("The archive holds a path outside its folder.")
            bundle.extractall(staging)  # noqa: S202 - every path was checked above
    else:
        with tarfile.open(archive) as bundle:
            bundle.extractall(staging, filter="data")
    # Archives often hold one folder. Lift its content up.
    inner = list(staging.iterdir())
    source = inner[0] if len(inner) == 1 and inner[0].is_dir() else staging
    for name in part.drop:
        dropped = source / name
        shutil.rmtree(dropped) if dropped.is_dir() else dropped.unlink(missing_ok=True)
    (source / ".complete").touch()
    shutil.rmtree(target, ignore_errors=True)
    source.replace(target)
    shutil.rmtree(staging, ignore_errors=True)
