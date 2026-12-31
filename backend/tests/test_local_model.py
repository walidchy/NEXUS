"""The built-in model: what its engine is asked for, with a pretend engine that writes down every request.

The real engine is tried by `python -m evals --builtin mind-quick` and in the numbers of PROGRESS.md.
"""

import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from nexus.infrastructure.hardware import Cores
from nexus.infrastructure.llama import threads
from nexus.providers.base import Call, Offer, Turn
from nexus.providers.choice import idle_for
from nexus.providers.local import BESIDE, LocalModel

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the pretend engine is a script with a first line")

ENGINE = """#!{python}
import http.server, json, os, socketserver, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
kept = sys.argv[sys.argv.index("--slot-save-path") + 1] if "--slot-save-path" in sys.argv else ""
log = open({log!r}, "a", buffering=1)
print(json.dumps({{"do": "start", "argv": sys.argv[1:]}}), file=log)

class Engine(http.server.BaseHTTPRequestHandler):
    def log_message(self, *said): ...
    def answer(self, code, body=b"", kind="application/json"):
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        said = b"# TYPE llamacpp:tokens_predicted_total counter\\nllamacpp:tokens_predicted_total 400\\nllamacpp:tokens_predicted_seconds_total 25\\n" \\
            b"llamacpp:prompt_tokens_total 3000\\nllamacpp:prompt_seconds_total 1.2e+1\\nllamacpp:requests_processing 0\\n"
        self.answer(200, said if self.path == "/metrics" else b"{{}}")
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + os.environ["LLAMA_API_KEY"]:
            return self.answer(401)
        if self.path.startswith("/slots/0"):
            action, path = self.path.split("action=")[1], os.path.join(kept, body["filename"])
            print(json.dumps({{"do": action, "file": body["filename"]}}), file=log)
            if action == "save":
                open(path, "w").write("what was read")
            return self.answer(200 if open(path).read() == "what was read" else 400)
        print(json.dumps({{"do": "read", "turns": [turn["content"] for turn in body["messages"]], "most": body["max_tokens"]}}), file=log)
        piece = json.dumps({{"choices": [{{"delta": {{"content": "Yes."}}, "finish_reason": "stop"}}]}})
        self.answer(200, f"data: {{piece}}\\n\\ndata: [DONE]\\n\\n".encode(), "text/event-stream")

class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):  # without the name of the computer, for which a Mac asks the network for half a minute
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address
Server(("127.0.0.1", port), Engine).serve_forever()
"""
TOOLS: list[Offer] = [{"name": "time.now", "description": "The clock.", "parameters": {}}]
OPENING: list[Turn] = [
    {"role": "system", "content": "You are NEXUS."},
    {"role": "user", "content": "Today is Sunday."},
    {"role": "assistant", "content": "Understood."},
]


class Bench:
    """A folder with a pretend engine, and models that use it one after the other."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.log, self.models = folder, folder / "log.jsonl", list[LocalModel]()
        (folder / "engine").mkdir()
        binary = folder / "engine" / "llama-server"
        binary.write_text(ENGINE.format(python=sys.executable, log=str(self.log)))
        binary.chmod(0o755)
        (folder / "qwen.gguf").write_text("weights")

    def model(self, **options: Any) -> LocalModel:
        """NEXUS started anew."""
        made = LocalModel(
            self.folder / "engine", self.folder / "qwen.gguf", "Built-in", kept=self.folder / "read", **options
        )
        self.models.append(made)
        return made

    def did(self) -> list[Any]:
        """What the engine was asked since the last look, without its starts."""
        lines = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.log.write_text("")
        return [line["turns"] if line["do"] == "read" else line["do"] for line in lines if line["do"] != "start"]

    @property
    def files(self) -> list[str]:
        return sorted(path.name for path in (self.folder / "read").iterdir())


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    made = Bench(tmp_path)
    yield made
    for model in made.models:
        await model.close()


async def ask(model: LocalModel, *said: str, opening: list[Turn] = OPENING) -> str:
    roles = ("user", "assistant")
    turns: list[Turn] = [*opening, *({"role": roles[place % 2], "content": text} for place, text in enumerate(said))]  # type: ignore[list-item]
    return "".join([str(piece) async for piece in model.converse(turns, TOOLS)])


async def test_the_instructions_are_read_once_and_put_back_at_every_start_after_that(bench: Bench) -> None:
    system, note, noted = (turn["content"] for turn in OPENING)
    assert await ask(bench.model(), "What time is it?") == "Yes."
    assert bench.did() == [[system, "."], "save", [system, note, noted, "What time is it?"]]
    assert len(bench.files) == 1 and bench.files[0].endswith(".read")
    await ask(bench.model(), "And in Tokyo?")
    assert bench.did() == ["restore", [system, note, noted, "And in Tokyo?"]], "nothing was read a second time"


async def test_a_call_has_everything_ready_before_the_request_comes(bench: Bench) -> None:
    system, note, noted = (turn["content"] for turn in OPENING)
    model = bench.model()
    assert not model.has_read(OPENING, TOOLS)
    await model.prepare(OPENING, TOOLS)
    assert bench.did() == [[system, "."], "save", [system, note, noted, "."]]
    assert model.has_read(OPENING, TOOLS)
    await model.prepare(OPENING, TOOLS)
    assert bench.did() == [], "it holds them already"
    await ask(model, "What time is it?")
    assert bench.did() == [[system, note, noted, "What time is it?"]]


async def test_other_instructions_are_read_anew_and_the_old_file_goes(bench: Bench) -> None:
    await ask(bench.model(), "Hello?")
    [before] = bench.files
    changed: list[Turn] = [{"role": "system", "content": "You are NEXUS 0.7."}, *OPENING[1:]]
    bench.did()
    await ask(bench.model(), "Hello?", opening=changed)
    assert bench.did()[:2] == [["You are NEXUS 0.7.", "."], "save"]
    [after] = bench.files
    assert after != before


async def test_a_file_the_engine_cannot_use_is_made_again(bench: Bench) -> None:
    await ask(bench.model(), "Hello?")
    (bench.folder / "read" / bench.files[0]).write_text("half of it")
    bench.did()
    assert await ask(bench.model(), "Hello?") == "Yes."
    assert bench.did()[:3] == ["restore", ["You are NEXUS.", "."], "save"]
    assert (bench.folder / "read" / bench.files[0]).read_text() == "what was read"


async def test_after_a_long_task_the_next_conversation_finds_the_instructions_again(bench: Bench) -> None:
    """The engine lets go of its oldest places after some thirty. On two cores the next question then waited 46 seconds."""
    model, said = bench.model(), ["Tidy my documents."]
    for number in range(9):
        await ask(model, *said)
        said += [f"call {number}", f"result {number}"]
    assert "restore" not in bench.did(), "a task that goes on is not interrupted"
    await ask(model, "What time is it?")
    assert bench.did()[0] == "restore"
    await ask(model, "And in Tokyo?")
    assert "restore" not in bench.did(), "a short conversation leaves them where they are"


async def test_the_engine_keeps_no_old_conversations_in_memory(bench: Bench) -> None:
    await ask(bench.model(), "Hello?")
    started = json.loads(bench.log.read_text().splitlines()[0])["argv"]
    assert started[started.index("--cache-ram") + 1] == "0"
    assert not any("sk" in word or len(word) == 32 for word in started), "the key is not on the command line"


@pytest.mark.parametrize(("memory", "minutes"), [(6, 10), (8, 10), (16, 60), (32, 240)])
def test_a_small_computer_gets_its_memory_back_early(memory: float, minutes: float) -> None:
    assert idle_for(memory) == minutes * 60


@pytest.mark.parametrize(
    ("processor", "cores", "writing", "reading"),
    [
        ("i5-1235U, two fast cores and eight slow ones", Cores(2, 8, 12), 6, 9),
        ("i3-1215U, two fast cores and four slow ones", Cores(2, 4, 8), 4, 5),
        ("Pentium 8505, one fast core and four slow ones", Cores(1, 4, 6), 3, 4),
        ("i5-1240P, four fast cores and eight slow ones", Cores(4, 8, 16), 4, 11),
        ("i7-12700H, six fast cores and eight slow ones", Cores(6, 8, 20), 4, 13),
        ("i5-8250U, four cores that do two things each", Cores(4, 0, 8), 3, 3),
        ("Ryzen 5 5500U, six cores that do two things each", Cores(6, 0, 12), 4, 5),
        ("Ryzen 7 5800X, eight cores that do two things each", Cores(8, 0, 16), 4, 7),
        ("the machine of GitHub", Cores(2, 0, 4), 4, 4),
        ("two cores of a server", Cores(2, 0, 2), 2, 2),
        ("one core", Cores(1, 0, 1), 1, 1),
    ],
)
def test_an_answer_is_written_by_a_few_fast_cores_and_read_by_all_but_one(
    processor: str, cores: Cores, writing: int, reading: int
) -> None:
    assert threads(cores) == (writing, reading), processor
    assert cores.threads <= 4 or writing <= cores.threads / 2, "half of the processor is left to the user"


async def test_the_engine_is_told_how_many_threads_write_and_how_many_read(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("nexus.infrastructure.hardware.cores", lambda: Cores(2, 8, 12))
    await ask(bench.model(), "Hello?")
    started = json.loads(bench.log.read_text().splitlines()[0])["argv"]
    assert started[started.index("--threads") + 1] == "6"
    assert started[started.index("--threads-batch") + 1] == "9"
    assert "--device" not in started, "a model of this size takes the graphics where the engine knows them"


async def test_the_engine_says_how_fast_it_was_also_after_it_was_let_go(bench: Bench) -> None:
    model = bench.model()
    assert await model.speed() is None, "it was never started"
    await ask(model, "Hello?")
    assert await model.speed() == (16.0, 250.0)
    await model.close()
    assert await model.speed() == (16.0, 250.0)


async def test_what_is_known_about_a_turn_stands_beside_it(bench: Bench) -> None:
    """In the same words each time the turn is sent, because the engine reads a turn that has changed anew."""
    model, opening = bench.model(), [turn["content"] for turn in OPENING]
    call: Call = {"id": "1", "name": "app.open", "arguments": {"app": "Notepad"}}
    begins: list[Turn] = [*OPENING, {"role": "user", "content": "open Notepad"}]
    goes_on: list[Turn] = [
        *begins,
        {"role": "assistant", "content": "Notepad it is.", "calls": [call]},
        {"role": "tool", "content": "OK. Opened Notepad.", "call": call},
    ]

    async def converse(turns: list[Turn]) -> list[str]:
        async for _ in model.converse(turns, TOOLS):
            pass
        read: list[str] = bench.did()[-1]
        return read

    BESIDE.set(lambda turn: f" [{turn['role']}]" if "Notepad" in turn["content"] else "")
    try:
        assert await converse(begins) == [*opening, "open Notepad [user]"]
        assert await converse(goes_on) == [
            *opening,
            "open Notepad [user]",
            "Notepad it is.",
            "OK. Opened Notepad. [tool]",
        ]
    finally:
        BESIDE.set(None)
    assert await converse(begins) == [*opening, "open Notepad"], "it was for that task"
