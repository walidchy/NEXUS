"""What the processor is made of, read from what Windows and Linux say about processors that are not here."""

import struct
from pathlib import Path

import psutil
import pytest

from nexus.infrastructure import hardware


def described(*cores: tuple[int, int]) -> bytes:
    """What Windows writes for cores of a class, each with so many threads: SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX."""
    entries, at = [], 0
    for kind, threads in cores:
        mask = ((1 << threads) - 1) << at
        at += threads
        entries.append(struct.pack("<IIBB20xHQH6x", 0, 48, threads > 1, kind, 1, mask, 0))
    return b"".join(entries)


def test_windows_tells_the_fast_cores_from_the_slow_ones() -> None:
    laptop = described((1, 2), (1, 2), *[(0, 1)] * 8)  # an i5-1235U
    assert hardware._kinds_from_windows(laptop) == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]
    alike = described(*[(0, 2)] * 6)
    assert hardware._kinds_from_windows(alike) == [0] * 6
    # Entries of another kind and of another length are stepped over: a package, and a core in two groups.
    package = struct.pack("<IIBB20xHQH6x", 3, 48, 0, 0, 1, 15, 0)
    long = struct.pack("<IIBB20xHQH6xQH6x", 0, 64, 1, 1, 2, 3, 0, 3, 1)
    assert hardware._kinds_from_windows(package + long + described((0, 1))) == [1, 0]
    assert hardware._kinds_from_windows(b"") == []


def test_linux_tells_them_apart_where_there_are_two_kinds(tmp_path: Path) -> None:
    siblings = {0: "0-1", 1: "0-1", 2: "2-3", 3: "2-3", **{one: str(one) for one in range(4, 12)}}
    for one, written in siblings.items():
        folder = tmp_path / "system" / "cpu" / f"cpu{one}" / "topology"
        folder.mkdir(parents=True)
        (folder / "thread_siblings_list").write_text(written + "\n")
    assert hardware._kinds_from_linux(tmp_path) == [], "without the two lists all cores are alike"
    for name, written in (("cpu_core", "0-3\n"), ("cpu_atom", "4-9,10,11\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "cpus").write_text(written)
    assert hardware._kinds_from_linux(tmp_path) == [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]


def test_this_computer_has_as_many_cores_as_its_system_counts() -> None:
    found = hardware.cores()
    assert found.threads == psutil.cpu_count()
    assert found.fast >= 1 and found.all == (psutil.cpu_count(logical=False) or psutil.cpu_count())


@pytest.mark.parametrize("broken", [OSError("no"), ValueError("odd"), AttributeError("old")])
def test_a_system_that_does_not_say_has_only_fast_cores(broken: Exception, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> list[int]:
        raise broken

    monkeypatch.setattr(hardware, "_kinds_from_linux", refuse)
    monkeypatch.setattr(hardware, "_kinds_from_windows", refuse)
    hardware.cores.cache_clear()
    try:
        assert hardware.cores().slow == 0 and hardware.cores().fast >= 1
    finally:
        hardware.cores.cache_clear()


def test_the_kinds_of_the_cores_are_said_where_there_are_two() -> None:
    laptop = {
        "system": "Windows 11", "processor": "12th Gen Intel(R) Core(TM) i5-1235U", "cores": 10, "slow_cores": 8,
        "threads": 12, "memory_gb": 15.7, "graphics": [], "sound": {"available": False},
    }  # fmt: skip
    assert "10 cores (2 fast and 8 slow) and 12 threads" in hardware.written(laptop)
    assert "10 cores and 12 threads" in hardware.written({**laptop, "slow_cores": 0})


@pytest.mark.parametrize(
    ("cores", "threads"),
    [
        ((2, 8, 12), 2),  # an i5-1235U: two fast cores are done sooner than two of them and two slow ones together
        ((4, 8, 16), 4),  # an i5-12500H
        ((8, 0, 16), 4),
        ((2, 0, 4), 2),
        ((1, 4, 6), 2),
    ],
)
def test_a_sentence_is_read_and_said_by_the_fast_cores(
    cores: tuple[int, int, int], threads: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hardware, "cores", lambda: hardware.Cores(*cores))
    assert hardware.hands() == threads


@pytest.mark.parametrize(
    ("total", "available", "there_is"), [(16, 7.5, True), (16, 3.5, False), (8, 3.2, True), (8, 2.0, False)]
)
def test_a_model_stays_in_memory_only_where_nobody_misses_it(
    total: float, available: float, there_is: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Memory:
        def __init__(self) -> None:
            self.total, self.available = int(total * (1 << 30)), int(available * (1 << 30))

    monkeypatch.setattr(hardware.psutil, "virtual_memory", Memory)
    assert hardware.plenty() is there_is
