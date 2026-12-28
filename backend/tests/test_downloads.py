"""Optional parts: fetched from an address that never changes, kept only when they are what they should be."""

import hashlib
from pathlib import Path

import httpx
import pytest

from nexus.application.bus import Bus
from nexus.infrastructure import downloads as module
from nexus.infrastructure.downloads import PACKS, PARTS, Downloads, File, Pack, Part

ENCODER, TOKENS = b"encoder" * 5000, b"tokens\n" * 40
BASE = "https://models.example/commit/"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    """A small model in two files, as the hearing is."""
    files = (File("encoder.onnx", sha(ENCODER), len(ENCODER)), File("tokens.txt", sha(TOKENS), len(TOKENS)))
    part = Part("ears-model", BASE, "", len(ENCODER) + len(TOKENS), "ears", files=files)
    monkeypatch.setitem(PARTS, part.id, part)
    monkeypatch.setitem(PACKS, "test-ears", Pack("test-ears", "ears", "Hearing", "", "CC BY 4.0", (part.id,)))


def server(files: dict[str, bytes], seen: list[str] | None = None, cut_after: int | None = None) -> httpx.AsyncClient:
    def answer(request: httpx.Request) -> httpx.Response:
        name = str(request.url).removeprefix(BASE)
        if seen is not None:
            seen.append(f"{name} {request.headers.get('range', '')}".strip())
        if name not in files:
            return httpx.Response(404)
        data = files[name]
        if given := request.headers.get("range"):
            begin = int(given.removeprefix("bytes=").rstrip("-"))
            return httpx.Response(206, content=data[begin:])
        return httpx.Response(200, content=data if cut_after is None else data[:cut_after])

    return httpx.AsyncClient(transport=httpx.MockTransport(answer))


async def install(downloads: Downloads, pack: str = "test-ears") -> module.DownloadState:
    downloads.start(pack)
    await downloads._running[pack]
    return downloads._states[pack]


async def test_a_folder_of_files_arrives_whole(tmp_path: Path, catalogue: None) -> None:
    downloads = Downloads(tmp_path, Bus(), server({"encoder.onnx": ENCODER, "tokens.txt": TOKENS}))
    assert not downloads.ready("test-ears")
    state = await install(downloads)
    assert (state.state, state.error) == ("ready", None)
    folder = downloads.path("ears-model")
    assert folder == tmp_path / "ears" / "ears-model"
    assert (folder / "encoder.onnx").read_bytes() == ENCODER
    assert (folder / "tokens.txt").read_bytes() == TOKENS
    assert downloads.ready("test-ears")
    assert not list(tmp_path.rglob("*.part"))
    assert not list(tmp_path.rglob("*.new"))


async def test_a_file_that_is_not_the_expected_one_installs_nothing(tmp_path: Path, catalogue: None) -> None:
    downloads = Downloads(tmp_path, Bus(), server({"encoder.onnx": ENCODER, "tokens.txt": b"something else"}))
    state = await install(downloads)
    assert state.state == "failed"
    assert state.error == "The file is not the expected one, so it was removed."
    assert not downloads.ready("test-ears")
    assert not downloads.path("ears-model").exists()


async def test_what_arrived_whole_is_not_fetched_twice(tmp_path: Path, catalogue: None) -> None:
    await install(Downloads(tmp_path, Bus(), server({"encoder.onnx": ENCODER})))  # the second file is missing
    seen: list[str] = []
    downloads = Downloads(tmp_path, Bus(), server({"encoder.onnx": ENCODER, "tokens.txt": TOKENS}, seen))
    state = await install(downloads)
    assert state.state == "ready"
    assert seen == ["tokens.txt"]
    assert (downloads.path("ears-model") / "encoder.onnx").read_bytes() == ENCODER


async def test_a_cut_download_continues_where_it_stopped(tmp_path: Path, catalogue: None) -> None:
    files = {"encoder.onnx": ENCODER, "tokens.txt": TOKENS}
    first = await install(Downloads(tmp_path, Bus(), server(files, cut_after=1000)))
    assert first.state == "failed"  # a thousand bytes are not the file
    partial = tmp_path / "ears" / "ears-model.new" / "encoder.onnx.part"
    partial.parent.mkdir(parents=True, exist_ok=True)
    partial.write_bytes(ENCODER[:1000])  # what a cut connection leaves behind
    seen: list[str] = []
    downloads = Downloads(tmp_path, Bus(), server(files, seen))
    assert (await install(downloads)).state == "ready"
    assert seen[0] == "encoder.onnx bytes=1000-"
    assert (downloads.path("ears-model") / "encoder.onnx").read_bytes() == ENCODER


async def test_a_model_from_an_older_nexus_is_kept(tmp_path: Path, catalogue: None) -> None:
    """Before, the hearing came as one archive. What it left on the disk is still the hearing: nothing is fetched again."""
    old = tmp_path / "ears" / "ears-model"
    old.mkdir(parents=True)
    (old / "encoder.onnx").write_bytes(b"as it was unpacked then")
    (old / ".complete").touch()
    seen: list[str] = []
    downloads = Downloads(tmp_path, Bus(), server({}, seen))
    assert downloads.ready("test-ears")
    assert (await install(downloads)).state == "ready"
    assert seen == []
    assert (old / "encoder.onnx").read_bytes() == b"as it was unpacked then"


async def test_files_keep_the_folders_they_come_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A voice has its model in one folder and the way somebody speaks in another."""
    files = (File("onnx/model.onnx", sha(ENCODER), len(ENCODER)), File("voices/george.bin", sha(TOKENS), len(TOKENS)))
    part = Part("a-voice", BASE, "", len(ENCODER) + len(TOKENS), "voice", files=files)
    monkeypatch.setitem(PARTS, part.id, part)
    monkeypatch.setitem(PACKS, "test-voice", Pack("test-voice", "voice", "Voice", "", "Apache-2.0", (part.id,)))
    downloads = Downloads(tmp_path, Bus(), server({"onnx/model.onnx": ENCODER, "voices/george.bin": TOKENS}))
    assert (await install(downloads, "test-voice")).state == "ready"
    assert (downloads.path(part.id) / "onnx" / "model.onnx").read_bytes() == ENCODER
    assert (downloads.path(part.id) / "voices" / "george.bin").read_bytes() == TOKENS


def test_the_hearing_comes_from_an_address_that_cannot_change() -> None:
    """A release asset can be replaced under the same name. A commit cannot."""
    part = PARTS["parakeet"]
    assert part.url.startswith("https://huggingface.co/")
    assert len(part.url.rstrip("/").rsplit("/", 1)[1]) == 40  # a full commit, not a branch
    assert {file.name for file in part.files} == {
        "encoder.int8.onnx",
        "decoder.int8.onnx",
        "joiner.int8.onnx",
        "tokens.txt",
    }
    assert all(len(file.sha256) == 64 for file in part.files)
    assert part.bytes == sum(file.bytes for file in part.files)
    # Where the engine looks for it, which is also where an older NEXUS unpacked it.
    assert Downloads(Path("models"), Bus()).path("parakeet") == Path("models") / "ears" / "parakeet"
