"""The flight recorder of the voice: what it writes, what it never writes, and what the report counts from it."""

import json
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from nexus.cli import app
from nexus.infrastructure import hardware
from nexus.infrastructure.sound import BLOCK, RATE
from nexus.voice import report
from nexus.voice.recorder import Recorder, heard_is_kept, read

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def lines(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "voice.jsonl").read_text(encoding="utf-8").splitlines()]


def test_a_sentence_is_counted_and_its_words_are_not_written(tmp_path: Path) -> None:
    recorder = Recorder(tmp_path)
    recorder.note("heard", seconds=2.4, **recorder.said("I told her we would come on Sunday"))
    (line,) = lines(tmp_path)
    assert (line["kind"], line["seconds"], line["words"]) == ("heard", 2.4, 8)
    assert "Sunday" not in json.dumps(line), "what was said in the room stays in the room"


def test_in_a_trial_the_words_are_kept_and_three_seconds_of_sound_around_a_call(tmp_path: Path) -> None:
    trial = True
    recorder = Recorder(tmp_path, lambda: trial)
    assert recorder.said("open Chrome") == {"words": 2, "text": "open Chrome"}
    block = np.full(BLOCK, 1000, np.int16)
    for _ in range(40):
        recorder.sound(block)
    recorder.clip()
    for _ in range(20):
        recorder.sound(block)
    (noted,) = [line for line in lines(tmp_path) if line["kind"] == "clip"]
    with wave.open(str(tmp_path / "clips" / noted["file"])) as clip:
        assert (clip.getframerate(), clip.getnchannels()) == (RATE, 1)
        assert 2.8 <= clip.getnframes() / RATE <= 3.1
    # The trial is over: nothing of the room is held any more, and a call leaves no sound.
    trial = False
    recorder.sound(block)
    recorder.clip()
    for _ in range(20):
        recorder.sound(block)
    assert len(list((tmp_path / "clips").iterdir())) == 1


@pytest.mark.parametrize(
    ("until", "kept"),
    [
        ("", False),
        ("not a time", False),
        ((NOW + timedelta(hours=23)).isoformat(), True),
        ((NOW - timedelta(minutes=1)).isoformat(), False),
        ((NOW + timedelta(days=3)).isoformat(), False),  # asked for more than a day at once: not asked for at all
    ],
)
def test_words_are_kept_for_a_day_at_most_and_only_when_asked(until: str, kept: bool) -> None:
    assert heard_is_kept(until, NOW) is kept


def test_what_is_older_than_a_week_is_removed(tmp_path: Path) -> None:
    recorder = Recorder(tmp_path)
    recorder.note("mode", to="sleeping")
    old = {"at": (datetime.now(UTC) - timedelta(days=8)).isoformat(timespec="milliseconds"), "kind": "mode"}
    file = tmp_path / "voice.jsonl"
    file.write_text(json.dumps(old) + "\n" + file.read_text(encoding="utf-8") + "half a line", encoding="utf-8")
    recorder.tidy()
    assert [line["kind"] for line in read(file)] == ["mode"]
    assert read(file, datetime.now(UTC) + timedelta(minutes=1)) == []


def test_a_nexus_under_test_writes_nowhere() -> None:
    recorder = Recorder(None)
    recorder.note("call", by="phrase")
    recorder.clip()
    recorder.rest()
    assert recorder.file is None


# -- what the report counts ----------------------------------------------------------------------------------------


def event(t: float, kind: str, **facts: object) -> dict:
    return {"at": "2026-12-27T10:00:00.000+00:00", "t": t, "run": "1", "kind": kind, **facts}


ROOM = [
    event(0, "mode", to="sleeping", was="off"),
    # The television says something like its name, and nobody follows it up.
    event(1800.0, "call", by="phrase", phrase="hey_jarvis", score=0.81, taken=True, during="sleeping"),
    event(1800.05, "summon", view="overlay"),
    event(1800.1, "mode", to="listening", was="sleeping"),
    event(1800.7, "audio", kind_of="speech", seconds=0.6),
    event(1803.0, "heard", seconds=2.0, read_ms=400, words=6),
    event(1803.0, "decision", to_nexus=False, why="no name, and no order it knows", did="nothing"),
    event(1812.0, "mode", to="sleeping", was="listening"),
    event(1872.0, "rest", cpu=0.5, memory_mb=300, processes=1),
    event(1932.0, "rest", cpu=1.5, memory_mb=320, processes=1),
    # The user calls, and asks for something.
    event(3600.0, "call", by="phrase", phrase="hey_jarvis", score=0.97, taken=True, during="sleeping"),
    event(3600.1, "summon", view="overlay"),
    event(3600.2, "mode", to="listening", was="sleeping"),
    event(3600.4, "call", by="phrase", phrase="hey_jarvis", score=0.9, taken=False, during="listening"),
    event(3603.0, "heard", seconds=1.5, read_ms=300, waited_ms=1100, pieces=2, words=5),
    event(3603.0, "decision", to_nexus=True, why="right after a call", did="order"),
    event(3603.5, "reply", plan=False, letters=40),
    event(3603.5, "summon", view="overlay"),
    event(3604.2, "audio", kind_of="speech", seconds=2.0),
    event(3606.2, "mode", to="listening", was="speaking"),
    event(3618.5, "mode", to="sleeping", was="listening"),
    event(7200.0, "mode", to="off", was="sleeping"),
]


def test_a_call_that_no_request_followed_is_where_a_false_activation_is() -> None:
    found = report.summary(ROOM)
    assert found["calls"] == {
        "all": 2, "phrase": 2, "claps": 0, "dropped": 1, "with_request": 1, "without_request": 1,
        "without_request_per_hour": 0.5,
    }  # fmt: skip
    assert found["hours"] == {"resting": 1.99, "awake": 0.01}
    assert (found["windows"], found["spoken"]) == (3, 2)
    assert (found["heard"]["sentences"], found["heard"]["paused"]) == (2, 1)
    assert found["heard"]["why"] == {
        "not to NEXUS: no name, and no order it knows": 1,
        "to NEXUS: right after a call": 1,
    }


def test_time_is_counted_from_the_end_of_the_sentence_to_the_first_word_aloud() -> None:
    times = report.summary(ROOM)["latency_ms"]
    assert times["call_to_window"] == {"p50": 50, "p95": 100, "n": 2}
    assert times["call_to_sound"] == {"p50": 700, "p95": 700, "n": 1}, "the second call was answered by an order"
    # How long it waited is in the line. One written by an older NEXUS has 0.6 s of silence, and then the reading.
    assert times["speech_end_to_text"] == {"p50": 1000, "p95": 1100, "n": 2}
    assert times["speech_end_to_reply"] == {"p50": 1600, "p95": 1600, "n": 1}
    assert times["speech_end_to_voice"] == {"p50": 2300, "p95": 2300, "n": 1}
    assert report.summary(ROOM)["rest"] == {"readings": 2, "cpu": 1.0, "cpu_max": 1.5, "memory_mb": 310}


def test_the_report_reads_like_a_sentence_and_says_what_is_missing() -> None:
    text = report.written(report.summary(ROOM), {"service": 1, "window": 1, "model": 0})
    assert "1 were followed by a request, 1 by none: 0.5 an hour" in text
    assert "from the end of a sentence to the first word aloud: 2300 ms in the middle" in text
    assert "1 had a pause in the middle" in text
    assert "Processes now: 1 service, 1 window, 0 model." in text
    empty = report.written(report.summary([]))
    assert "not measured yet" in empty and "0 by none." in empty


def test_two_runs_of_nexus_are_not_measured_against_each_other() -> None:
    again = [dict(line, run="2", t=line["t"] - 1000) for line in ROOM[:3]]
    assert report.summary([*ROOM, *again])["calls"]["all"] == 3


# -- this computer -------------------------------------------------------------------------------------------------


def test_the_computer_is_described_without_being_changed() -> None:
    found = hardware.probe()
    assert found["threads"] >= 1 and found["memory_gb"] > 0 and found["processor"]
    assert isinstance(found["graphics"], list) and "available" in found["sound"]
    text = hardware.written(found)
    assert found["processor"] in text and "Graphics:" in text
    assert set(hardware.processes()) == {"service", "window", "model"}


def test_the_report_is_printed_from_the_command_line(tmp_path: Path) -> None:
    (tmp_path / "logs").mkdir()
    now = datetime.now(UTC).isoformat(timespec="milliseconds")
    written = "".join(json.dumps({**line, "at": now}) + "\n" for line in ROOM)
    (tmp_path / "logs" / "voice.jsonl").write_text(written, encoding="utf-8")
    answer = CliRunner().invoke(app, ["report", "--home", str(tmp_path)])
    said = " ".join(answer.output.split())
    assert answer.exit_code == 0, answer.output
    assert "1 were followed by a request, 1 by none" in said and "Graphics:" in said
    nobody = CliRunner().invoke(app, ["report", "--home", str(tmp_path / "nobody")])
    assert nobody.exit_code == 0 and "is empty" in nobody.output
