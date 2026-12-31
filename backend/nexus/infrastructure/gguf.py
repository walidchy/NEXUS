"""Files of weights, as llama.cpp keeps them (GGUF), and the one thing that is changed in them here.

What hears Darija comes with weights in “bfloat16”. The engine multiplies those quickly on the processors of Intel and AMD.
For a chip by Apple it has no fast way and goes from number to number. The same numbers as ordinary half floats take the same
room, and there it multiplies eight of them at once.
"""

import shutil
import struct
from pathlib import Path
from typing import BinaryIO, NamedTuple

import numpy as np

_F16, _BF16 = 1, 30
# How many bytes a value takes, by the number of its kind. Texts and lists say their length themselves.
_BYTES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
_TEXT, _LIST = 8, 9
_ALIGNED = b"general.alignment"


class Tensor(NamedTuple):
    kind: int
    kind_at: int
    """Where in the file its kind is written."""
    size: int
    """How many numbers it has."""
    at: int
    """Where in the file they begin."""


def tensors(file: BinaryIO) -> list[Tensor]:
    if file.read(4) != b"GGUF":
        raise ValueError("This is no file of weights.")
    _version, count, values = _read(file, "<IQQ")
    step = 32
    for _ in range(values):
        name = _text(file)
        (kind,) = _read(file, "<I")
        value = _value(file, kind)
        if name == _ALIGNED:
            step = int.from_bytes(value, "little")
    found = []
    for _ in range(count):
        _text(file)
        (sides,) = _read(file, "<I")
        size = 1
        for side in _read(file, f"<{sides}Q"):
            size *= side
        kind_at = file.tell()
        kind, begins = _read(file, "<IQ")
        found.append((kind, kind_at, size, begins))
    first = -(-file.tell() // step) * step
    return [Tensor(kind, kind_at, size, first + begins) for kind, kind_at, size, begins in found]


def as_half_floats(source: Path, target: Path) -> None:
    """The same weights with half floats in place of “bfloat16”. What is too large for a half float stays what it was."""
    partial = target.with_name(target.name + ".part")
    try:
        shutil.copyfile(source, partial)
        with partial.open("r+b") as file:
            for one in tensors(file):
                if one.kind == _BF16:
                    _halve(file, one)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def _halve(file: BinaryIO, one: Tensor) -> None:
    file.seek(one.at)
    numbers = np.frombuffer(file.read(2 * one.size), np.uint16)
    # It is the upper half of an ordinary float.
    with np.errstate(over="ignore"):
        halves = (numbers.astype(np.uint32) << 16).view(np.float32).astype(np.float16)
    if len(halves) != one.size:
        raise ValueError("This file of weights ends too early.")
    if np.isfinite(halves).all():
        file.seek(one.at)
        file.write(halves.tobytes())
        file.seek(one.kind_at)
        file.write(struct.pack("<I", _F16))


def _read(file: BinaryIO, form: str) -> tuple[int, ...]:
    return struct.unpack(form, file.read(struct.calcsize(form)))


def _text(file: BinaryIO) -> bytes:
    (length,) = _read(file, "<Q")
    return file.read(length)


def _value(file: BinaryIO, kind: int) -> bytes:
    if kind == _TEXT:
        return _text(file)
    if kind == _LIST:
        inner, count = _read(file, "<IQ")
        if inner in _BYTES:
            file.seek(_BYTES[inner] * count, 1)
        else:
            for _ in range(count):
                _value(file, inner)
        return b""
    if kind not in _BYTES:
        raise ValueError(f"This file of weights says something of an unknown kind: {kind}.")
    return file.read(_BYTES[kind])
