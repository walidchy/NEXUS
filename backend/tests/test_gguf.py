"""Weights that are written anew in the numbers that a chip by Apple is quick with."""

import struct
from pathlib import Path

import numpy as np
import pytest

from nexus.infrastructure.gguf import as_half_floats, tensors
from nexus.voice import hearing

FLOAT, HALF, BRAIN = 0, 1, 30
SMALL = np.array([0.5, -1.25, 3.0e-5, 0.0, 65504.0, -2.0], np.float32)
LARGE = np.array([1.0, 1.0e30], np.float32)


def text(words: str) -> bytes:
    return struct.pack("<Q", len(words)) + words.encode()


def brain(numbers: np.ndarray) -> bytes:
    """The upper half of each ordinary float, as these weights come."""
    return bytes((numbers.view(np.uint32) >> 16).astype(np.uint16).tobytes())


def written(file: Path, aligned: int = 64) -> Path:
    """A small file of the same kind, with every sort of remark such files have, and with three tensors."""
    remarks = [
        text("general.name") + struct.pack("<I", 8) + text("a small one"),
        text("general.alignment") + struct.pack("<II", 4, aligned),
        text("clip.audio.mean") + struct.pack("<IIQ3f", 9, 6, 3, 0.1, 0.2, 0.3),
        text("tokens") + struct.pack("<IIQ", 9, 8, 2) + text("one") + text("two"),
        text("clip.has_audio") + struct.pack("<I?", 7, True),
    ]
    parts = [
        ("plain", FLOAT, SMALL.tobytes(), (6,)),
        ("quick", BRAIN, brain(SMALL), (2, 3)),
        ("wide", BRAIN, brain(LARGE), (2,)),
    ]
    listed, body = b"", b""
    for name, kind, numbers, sides in parts:
        body += bytes(-len(body) % aligned)
        listed += text(name) + struct.pack(f"<I{len(sides)}QIQ", len(sides), *sides, kind, len(body))
        body += numbers
    head = b"GGUF" + struct.pack("<IQQ", 3, len(parts), len(remarks)) + b"".join(remarks) + listed
    file.write_bytes(head + bytes(-len(head) % aligned) + body)
    return file


def numbers_of(file: Path, at: int, kind: type) -> np.ndarray:
    with file.open("rb") as opened:
        one = tensors(opened)[at]
        opened.seek(one.at)
        return np.frombuffer(opened.read(one.size * np.dtype(kind).itemsize), kind)


def test_the_numbers_stay_the_same_and_only_their_kind_changes(tmp_path: Path) -> None:
    came = written(tmp_path / "weights-BF16.gguf")
    as_half_floats(came, made := tmp_path / "weights-F16.gguf")
    with came.open("rb") as before, made.open("rb") as after:
        one, other = tensors(before), tensors(after)
    assert [tensor.kind for tensor in one] == [FLOAT, BRAIN, BRAIN]
    assert [tensor.kind for tensor in other] == [FLOAT, HALF, BRAIN], "1e30 does not fit into a half float"
    assert [tensor.at for tensor in one] == [tensor.at for tensor in other]
    assert came.stat().st_size == made.stat().st_size
    assert numbers_of(made, 0, np.float32).tolist() == SMALL.tolist()
    kept = (numbers_of(came, 1, np.uint16).astype(np.uint32) << 16).view(np.float32)
    assert np.abs(numbers_of(made, 1, np.float16).astype(np.float32) - kept).max() < 3.1e-8
    assert numbers_of(made, 2, np.uint16).tobytes() == brain(LARGE)
    assert sorted(file.name for file in tmp_path.glob("weights*")) == ["weights-BF16.gguf", "weights-F16.gguf"]


@pytest.mark.parametrize(
    ("system", "chip", "changed"), [("darwin", "arm64", True), ("darwin", "x86_64", False), ("win32", "AMD64", False)]
)
def test_only_a_chip_by_apple_gets_half_floats_and_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system: str, chip: str, changed: bool
) -> None:
    monkeypatch.setattr(hearing.sys, "platform", system)
    monkeypatch.setattr(hearing.platform, "machine", lambda: chip)
    came, made = written(tmp_path / "weights-BF16.gguf"), tmp_path / "weights-F16.gguf"
    assert hearing._for_this_chip(came) == (made if changed else came)
    assert (came.is_file(), made.is_file()) == (not changed, changed), "the same weights are not kept twice"
    monkeypatch.setattr(hearing, "as_half_floats", None)
    assert hearing._for_this_chip(came) == (made if changed else came)


@pytest.mark.parametrize("broken", ["no weights", "cut off", "an unknown remark"])
def test_weights_that_cannot_be_changed_are_used_as_they_came(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    monkeypatch.setattr(hearing.sys, "platform", "darwin")
    monkeypatch.setattr(hearing.platform, "machine", lambda: "arm64")
    came = written(tmp_path / "weights-BF16.gguf")
    whole = came.read_bytes()
    match broken:
        case "no weights":
            came.write_bytes(b"something else")
        case "cut off":
            came.write_bytes(whole[: -len(LARGE) * 2 - 90])
        case _:
            came.write_bytes(whole.replace(text("general.name") + b"\x08", text("general.name") + b"\x63", 1))
    assert hearing._for_this_chip(came) == came
    assert [file.name for file in tmp_path.glob("weights*")] == [came.name]
