"""The two hearings, and above all the one for Darija: what its engine is asked, and what is made of the answer.

A pretend engine writes down every request. With `NEXUS_TEST_MODELS`, the real one reads a sentence as well.
"""

import base64
import io
import json
import os
import sys
import time
import wave
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import psutil
import pytest

from nexus.application.bus import Bus
from nexus.bootstrap import Nexus
from nexus.infrastructure.downloads import PACKS, PARTS, Downloads
from nexus.voice.engine import RATE, VoiceError, after_wake_word, is_call
from nexus.voice.hearing import Parakeet

ENGINE = """#!{python}
import http.server, json, os, socketserver, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
log = open({log!r}, "a", buffering=1)
print(json.dumps({{"argv": sys.argv[1:], "pid": os.getpid(), "graphics": os.environ.get("GGML_METAL_DEVICES")}}), file=log)

class Engine(http.server.BaseHTTPRequestHandler):
    def log_message(self, *said): ...
    def answer(self, code, body=b"{{}}"):
        self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        self.answer(200)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            return self.answer(401)
        print(json.dumps({{"path": self.path, "body": body}}), file=log)
        text = open({says!r}, encoding="utf-8").read()
        if text == "BROKEN":
            return self.answer(500)
        self.answer(200, json.dumps({{"choices": [{{"message": {{"content": text}}}}]}}).encode())

class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):  # without the name of the computer, for which a Mac asks the network for half a minute
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address
Server(("127.0.0.1", port), Engine).serve_forever()
"""


class Bench:
    def __init__(self, nexus: Nexus, folder: Path) -> None:
        self.nexus, self.log, self.says = nexus, folder / "log.jsonl", folder / "says.txt"
        self.voice, downloads = nexus.voice, nexus.downloads
        for part in ("engine", "fihria"):
            downloads.path(part).mkdir(parents=True)
            (downloads.path(part) / ".complete").touch()
        binary = downloads.path("engine") / "llama-server"
        binary.write_text(ENGINE.format(python=sys.executable, log=str(self.log), says=str(self.says)))
        binary.chmod(0o755)
        nexus.settings.update({"voice": {"hears": "darija"}})

    async def hears(self, answer: str, name: str = "", seconds: float = 1.0) -> Any:
        self.says.write_text(answer, encoding="utf-8")
        return await self.voice.transcribe(np.full(int(RATE * seconds), 0.5, np.float32), name)

    @property
    def did(self) -> list[Any]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.is_file() else []


@pytest.fixture
def bench(nexus: Nexus, tmp_path: Path) -> Iterator[Bench]:
    if sys.platform == "win32":
        pytest.skip("the pretend engine is a script with a first line")
    made = Bench(nexus, tmp_path)
    yield made
    made.voice.release()


async def test_the_engine_is_given_the_sound_and_nothing_else(bench: Bench) -> None:
    await bench.hears("language Darijaسلام")
    started, asked = bench.did
    given = started["argv"]
    assert given[given.index("--mmproj") + 1].endswith("mmproj-fihria-asr-0.6b-BF16.gguf")
    assert given[given.index("--ctx-size") + 1] == "2048" and given[given.index("--parallel") + 1] == "1"
    assert {"--jinja", "--no-mmproj-offload"} <= set(given) and given[given.index("--host") + 1] == "127.0.0.1"
    assert (given[given.index("--device") + 1], started["graphics"]) == ("none", "0"), "it is quicker without them"
    assert asked["path"] == "/v1/chat/completions" and asked["body"]["temperature"] == 0
    system, user = asked["body"]["messages"]
    assert system == {"role": "system", "content": ""}
    assert user["role"] == "user" and [part["type"] for part in user["content"]] == ["input_audio"]
    sound = user["content"][0]["input_audio"]
    assert sound["format"] == "wav"
    with wave.open(io.BytesIO(base64.b64decode(sound["data"]))) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 16_000)
        assert file.getnframes() == RATE


@pytest.mark.parametrize(
    ("answer", "text", "language"),
    [
        ("language Darijaالتلفون ديالي طاح وتهرس ليه l'écran", "التلفون ديالي طاح وتهرس ليه l'écran", "ary"),
        ("language DarijaOpen Spotify", "Open Spotify", "en"),  # the usual pattern takes “Open” for the language
        ("language DarijaOuvre mes téléchargements", "Ouvre mes téléchargements", "fr"),
        ("language Darija\nحل Chrome", "حل Chrome", "ary"),
        ("حل ليا يوتوب", "حل ليا يوتوب", "ary"),  # without the marker
        ("Open Spotify", "Open Spotify", "en"),
        ("language DarijaDarija is a language", "Darija is a language", "en"),
        # A whole sentence in another language is marked with that one. It used to stay: “language EnglishOpen Chrome”.
        ("language EnglishPlease open Chrome.", "Please open Chrome.", "en"),
        ("language EnglishEnglish is easy", "English is easy", "en"),
        ("language FrenchOuvre mes téléchargements", "Ouvre mes téléchargements", "fr"),
        ("language ArabicPlay some music", "Play some music", "en"),
        ("language None", "", "en"),
        ("language Darija", "", "en"),  # silence, a cough, a fan
        ("", "", "en"),
        ("language Darija ... ", "", "en"),
    ],
)
async def test_only_the_marker_is_taken_off(bench: Bench, answer: str, text: str, language: str) -> None:
    heard = await bench.hears(answer)
    assert (heard.text, heard.language, heard.seconds) == (text, language, 1.0)


async def test_the_name_is_given_to_it_only_when_it_was_just_called(bench: Bench) -> None:
    await bench.hears("language DarijaJarvis حل YouTube", "Jarvis")
    await bench.hears("language Darijaحل YouTube")
    assert [did["body"]["messages"][0]["content"] for did in bench.did[1:]] == ["Jarvis", ""]


async def test_a_model_that_repeats_itself_is_stopped(bench: Bench) -> None:
    await bench.hears("language Darijaحل", seconds=2)
    assert bench.did[-1]["body"]["max_tokens"] == 40 + 14 * 2


async def test_the_engine_runs_only_while_it_is_needed(bench: Bench) -> None:
    await bench.hears("language Darijaحل")
    await bench.hears("language Darijaسد")
    started = [did["pid"] for did in bench.did if "pid" in did]
    assert len(started) == 1 and bench.voice.loaded
    bench.voice.release()
    assert not bench.voice.loaded and _gone(started[0]), "its memory is given back with that of the other models"
    await bench.hears("language Darijaحل")
    assert len([did for did in bench.did if "pid" in did]) == 2


async def test_the_other_choice_ends_it(bench: Bench) -> None:
    await bench.hears("language Darijaحل")
    pid = bench.did[0]["pid"]
    bench.nexus.settings.update({"voice": {"hears": "european"}})
    assert not bench.voice.status()["ears"], "the other hearing was not downloaded here"
    with pytest.raises(VoiceError, match="not installed"):
        await bench.hears("")
    bench.voice.release()
    assert _gone(pid)


async def test_a_failure_is_said_and_the_next_sentence_starts_anew(bench: Bench) -> None:
    with pytest.raises(VoiceError, match="did not answer"):
        await bench.hears("BROKEN")
    assert (await bench.hears("language Darijaحل")).text == "حل"
    os.kill(bench.did[-2]["pid"], 9)
    time.sleep(0.2)
    assert (await bench.hears("language Darijaسد")).text == "سد"


async def test_an_engine_that_ends_at_once_is_not_waited_for(bench: Bench) -> None:
    (bench.nexus.downloads.path("engine") / "llama-server").write_text(f"#!{sys.executable}\nraise SystemExit(1)\n")
    began = time.monotonic()
    with pytest.raises(VoiceError, match="stopped while it was read"):
        await bench.hears("")
    assert time.monotonic() - began < 5


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_the_pack_holds_all_it_takes_to_hear_darija(tmp_path: Path) -> None:
    pack = PACKS["ears-darija"]
    assert pack.kind == "ears" and pack.parts == ("engine", "fihria") and pack.licence == "Apache-2.0"
    part = PARTS["fihria"]
    assert part.bytes == sum(file.bytes for file in part.files) and all(len(file.sha256) == 64 for file in part.files)
    assert "/resolve/9214202587e33a5d26772567df96ab529b5e5343/" in part.url, "one commit, which never changes"
    assert not Downloads(tmp_path, Bus()).ready("ears-darija")


@pytest.mark.parametrize(
    ("heard", "order", "called"),
    [
        ("جارفيس، حل ليا يوتوب", "حل ليا يوتوب", "yes"),
        ("جافيس حل Chrome", "حل Chrome", "yes"),
        ("هاي جارفيس", "", "yes"),
        ("نيكسوس، شحال فالساعة؟", "شحال فالساعة", "yes"),
        ("Jarvis حل ليا YouTube", "حل ليا YouTube", "yes"),
        ("Gerfis، سد كلشي", "سد كلشي", "yes"),
        ("Jarface حل YouTube", "حل YouTube", "yes"),
        ("جاري شرا طوموبيل جديدة", "", "no"),  # a neighbour
        ("رفيقي جا البارح", "", "no"),
        ("واش كتعرف شي حاجة على surface area", "", "no"),
    ],
)
def test_the_name_is_known_the_way_this_hearing_writes_it(heard: str, order: str, called: str) -> None:
    assert after_wake_word(heard) == (order, called)


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("Стоп.", "Stop."),
        ("сто", "Stop"),  # over the voice of NEXUS its end is lost now and then
        ("Stop it.", "Stop it."),
        ("Restart the fronton.", "Restart the frontend."),
        ("Hm.", ""),
    ],
)
def test_what_the_other_hearing_writes_is_put_right(tmp_path: Path, written: str, read: str) -> None:
    assert parakeet(tmp_path, lambda expected: (written, 0.0)).read(np.zeros(RATE, np.float32), "") == read


def parakeet(folder: Path, writes: Callable[[str], tuple[str, float]]) -> Parakeet:
    """The hearing with a pretend network behind it. What that writes, and how sure it is, hangs on what it expects."""

    def stream(expected: str) -> Any:
        text, sure = writes(expected)
        result = SimpleNamespace(text=text, ys_log_probs=[sure])
        return SimpleNamespace(accept_waveform=lambda rate, samples: None, result=result)

    hearing = Parakeet(Downloads(folder, Bus()))
    hearing._recogniser = SimpleNamespace(create_stream=stream, decode_stream=lambda stream: None)
    return hearing


def in_pieces(folder: Path) -> None:
    """A small list of pieces, in the order in which a network learnt to join them."""
    where = Downloads(folder, Bus()).path("parakeet")
    where.mkdir(parents=True)
    letters = ["<unk>", *"▁SspotifCcheraxm"]
    joined = ["po", "ti", "Ch", "ro", "me", "▁S", "▁Ch", "fy", "poti", "rome"]
    lines = [f"{piece} {at}" for at, piece in enumerate([*joined, *dict.fromkeys(letters), "y"])]
    (where / "tokens.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_a_second_reading_expects_the_names_in_the_pieces_that_the_network_writes(tmp_path: Path) -> None:
    in_pieces(tmp_path)
    told: list[str] = []

    def writes(expected: str) -> tuple[str, float]:
        told.append(expected)
        return ("Close Chrome.", -3.0) if "▁Ch rome" in expected else ("Close crow.", -1.0)

    hearing, sound = parakeet(tmp_path, writes), np.zeros(RATE, np.float32)
    assert hearing.read(sound, "") == "Close crow."
    assert hearing.again(sound, ("Spotify", "Chrome", "Übersee")) == "Close Chrome."
    # Its own two names stay, a name is also expected inside a sentence, and one with a foreign letter is left out.
    names, *pieces = told[1].split("/")[1:]
    assert names == "▁Ne x us" and pieces == ["▁S poti fy :2.0", "▁ s poti fy :2.0", "▁Ch rome :2.0", "▁ c h rome :2.0"]


@pytest.mark.parametrize(("sure", "taken"), [(-1.0, True), (-5.4, True), (-5.6, False), (-30.0, False)])
def test_a_second_reading_counts_only_when_it_is_nearly_as_likely(tmp_path: Path, sure: float, taken: bool) -> None:
    """“Take a seat” is TikTok for somebody who expects that, and by far less likely."""
    in_pieces(tmp_path)
    hearing = parakeet(tmp_path, lambda expected: ("TikTok.", sure) if ":2.0" in expected else ("Take a seat.", -1.0))
    sound = np.zeros(RATE, np.float32)
    hearing.read(sound, "")
    assert hearing.again(sound, ("Chrome",)) == ("TikTok." if taken else None)


def test_a_breath_is_no_okay_in_the_second_reading_either(tmp_path: Path) -> None:
    """The network writes “Okay.” when it hears breathing. The first reading leaves that out, and the second one made a yes of
    it: “okay, stop”, with its end said softly, would have allowed what NEXUS asked for."""
    in_pieces(tmp_path)
    hearing, sound = parakeet(tmp_path, lambda expected: ("Okay.", -1.0)), np.zeros(RATE, np.float32)
    assert hearing.read(sound, "") == "" and hearing.again(sound, ("Chrome",)) is None


class Twice:
    """A hearing that reads one thing, and another one when it is told what to expect."""

    pack, called, loaded = "ears", "Twice", True

    def __init__(self, first: str, second: str | None, bare: str | None = None) -> None:
        self.first, self.second, self.bare, self.expected = first, second, bare, list[tuple[str, ...]]()

    def load(self) -> None: ...

    def close(self) -> None: ...

    def read(self, samples: np.ndarray, name: str) -> str:
        return self.first

    def again(self, samples: np.ndarray, expected: Sequence[str]) -> str | None:
        self.expected.append(tuple(expected))
        return self.second if expected else self.bare


@pytest.mark.parametrize(
    ("first", "second", "understood", "times"),
    [
        ("Hope in the wind.", "Open WhatsApp.", "Open WhatsApp.", 1),
        ("Got us a leap.", "Go to sleep.", "Go to sleep.", 1),
        ("Hope in the wind.", "Hope in WhatsApp.", "Hope in the wind.", 1),  # that means nothing either
        ("Hope in the wind.", None, "Hope in the wind.", 1),
        ("Open YouTube.", "Open TikTok.", "Open YouTube.", 0),  # what is understood is not doubted
        ("Stop.", "Spotify.", "Stop.", 0),
        ("What do you think?", "Open WhatsApp.", "What do you think?", 0),  # a model answers that
    ],
)
async def test_a_short_sentence_that_means_nothing_is_read_twice(
    nexus: Nexus, first: str, second: str | None, understood: str, times: int
) -> None:
    ears = Twice(first, second)
    nexus.voice._hearings["european"] = ears
    nexus.downloads.ready = lambda pack: True  # type: ignore[method-assign]
    heard = await nexus.voice.transcribe(np.zeros(RATE * 2, np.float32))
    assert heard.text == understood and len(ears.expected) == times
    assert all({"Go to sleep", "Stop", "WhatsApp", "YouTube"} <= {*expected} for expected in ears.expected)
    # A long one is no order with a name in it.
    ears.expected.clear()
    await nexus.voice.transcribe(np.zeros(RATE * 4, np.float32))
    assert not ears.expected


async def test_next_song_is_not_its_name(nexus: Nexus) -> None:
    """The hearing is told to expect “Nexus”, and wrote it for “next song” of one voice in fifteen."""
    nexus.downloads.ready = lambda pack: True  # type: ignore[method-assign]
    for bare, understood in (("Next song.", "Next song."), ("Next us.", "Nexus."), (None, "Nexus.")):
        ears = nexus.voice._hearings["european"] = Twice("Nexus.", "Open Netflix.", bare)
        assert (await nexus.voice.transcribe(np.zeros(RATE, np.float32))).text == understood
        assert ears.expected == [()]


async def test_what_was_heard_is_put_right_before_anybody_reads_it(nexus: Nexus) -> None:
    nexus.downloads.ready = lambda pack: True  # type: ignore[method-assign]
    nexus.voice._hearings["european"] = Twice("Close you.", None)
    assert (await nexus.voice.transcribe(np.zeros(RATE, np.float32))).text == "Close YouTube."


@pytest.mark.parametrize(
    ("heard", "sure", "calls"),
    [
        ("Hey Jarvis.", 0.2, True),
        ("Hi Jarvis", 0.2, True),
        ("Fejok Jarvis.", 0.2, True),  # what an accent makes of “fi9”
        ("and now the weather. Wake up the Jarvis.", 0.2, True),  # a television was heard before it
        ("Hey Jarvis. Jarvis.", 0.2, True),
        ("Do you know Jarvis?", 0.7, False),  # it is talked about
        ("Tu connais Jarvis ?", 0.7, False),
        ("C'est Jarvis.", 0.7, False),
        ("This is Jarvis.", 0.95, True),  # what a clear call became next to a television
        ("I watched Jarvis yesterday.", 0.9, False),
        ("Jarvis Jarvis Jarvis Jarvis", 0.9, False),  # what the hearing makes of a noise when it repeats itself
        ("Jarvis.", 0.6, True),
        ("Jarvis.", 0.3, False),  # the same, once: the detector has to be half sure too
        ("Hey Travis.", 0.9, False),
        ("", 0.9, False),
        ("Hey Jarvis, what is the", 0.2, True),  # the order began in the same breath
        ("But the windows. Hey Jarvis, remind me to", 0.2, True),
        ("Wake up, Jarvis. Open night.", 0.2, True),
        ("Jarvis, open my", 0.6, True),
        ("Jarvis, open my", 0.3, False),
        ("The film has Jarvis in it", 0.8, False),
        ("هاي جارفيس", 0.2, True),
        ("فيق جارفيس حل ليا", 0.2, True),
        ("فيق جارفيس", 0.2, True),
        ("آ جافيس", 0.2, True),
        ("جارفيس", 0.6, True),
        ("عجبني جارفيس فالفيلم", 0.9, False),
        ("جاري", 0.9, False),
    ],
)
def test_a_doubtful_call_is_one_when_the_name_ends_it_or_begins_an_order(heard: str, sure: float, calls: bool) -> None:
    assert is_call(heard, sure) is calls


MODELS = os.environ.get("NEXUS_TEST_MODELS", "")


@pytest.mark.skipif(
    not (Path(MODELS) / "ears" / "fihria" / ".complete").is_file(), reason="needs the models of an installed NEXUS"
)
async def test_the_real_one_reads_an_order(nexus: Nexus) -> None:
    """In the voice of NEXUS itself, which says Darija well enough for this order. Its «حل ليا» sounds like “Hello” on a Mac,
    now and then. `-s` shows what it took."""
    nexus.downloads.folder = Path(MODELS)
    nexus.settings.update({"voice": {"hears": "darija", "speaker": "atlas"}})
    sound, rate = await nexus.voice.sound("دير ليا موسيقى", "ary")
    places = np.arange(0, len(sound) - 1, rate / RATE)
    still = np.zeros(RATE // 2, np.float32)
    order = np.concatenate([still, np.interp(places, np.arange(len(sound)), sound).astype(np.float32), still])
    began = time.monotonic()
    heard = await nexus.voice.transcribe(order)
    first = time.monotonic() - began
    again = await nexus.voice.transcribe(order)
    engine = nexus.voice.hearing._engine  # type: ignore[attr-defined]
    memory = psutil.Process(engine.process.pid).memory_info().rss
    print(f"“{heard.text}”, {first:.1f} s with the start and {time.monotonic() - began - first:.1f} s after it, "
          f"{memory / 1e9:.2f} GB")  # fmt: skip
    plan = nexus.operator.preview(heard.text)
    assert heard.language == "ary" and [step.tool for step in plan.steps] == ["media.play"], heard.text
    assert again.text == heard.text and (await nexus.voice.transcribe(np.zeros(RATE, np.float32))).text == ""
    nexus.voice.release()
    assert not engine.alive
