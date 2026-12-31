"""Who thinks: whose key goes where, what happens when a service cannot answer, and what a strong model is spared."""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from nexus.application.say import say
from nexus.bootstrap import Nexus, build
from nexus.domain.language.types import Language
from nexus.domain.plan import PlanState
from nexus.domain.services import address_of, key_name, service_at, whose
from nexus.infrastructure.database.engine import Database
from nexus.infrastructure.database.repositories import SettingsTable
from nexus.infrastructure.downloads import PACKS
from nexus.providers.base import Declined, ModelError, Why
from nexus.providers.choice import sensible
from nexus.providers.claude import Claude
from nexus.providers.openai import OpenAICompatible
from nexus.settings import SettingsStore, readable
from tests.fakes import FakeHands, FakeHost, FakeWeb, ScriptedModel, ScriptedService, Use

CLAUDE = "sk-ant-api03-a-key-of-a-test"
CREDIT = ModelError("Claude answered with an error (400): Your credit balance is too low.", "credit")
LOCAL = "The model on this computer answers now, and it will be a little slower."


# -- a pretend internet ----------------------------------------------------------------------------


@dataclass
class Internet:
    """Every request that would leave the computer ends here, whoever sends it."""

    answers: dict[str, Callable[[httpx.Request], httpx.Response]] = field(default_factory=dict)
    seen: list[httpx.Request] = field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if request.url.host not in self.answers:
            raise httpx.ConnectError("no such place")
        return self.answers[request.url.host](request)

    def asked(self, host: str, path: str = "") -> list[httpx.Request]:
        return [one for one in self.seen if one.url.host == host and one.url.path.endswith(path)]


@pytest.fixture
def internet(monkeypatch: pytest.MonkeyPatch) -> Internet:
    there = Internet()

    async def handle(_: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        await request.aread()
        return there.answer(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    return there


def anthropic(*models: str, refuses: httpx.Response | None = None) -> Callable[[httpx.Request], httpx.Response]:
    lines = [
        {"type": "message_start", "message": {}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Ready"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
        {"type": "message_stop"},
    ]

    def handle(request: httpx.Request) -> httpx.Response:
        if refuses is not None:
            return refuses
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": name} for name in models]})
        return httpx.Response(200, text="".join(f"data: {json.dumps(line)}\n\n" for line in lines))

    return handle


def openai(*models: str, only: str = "") -> Callable[[httpx.Request], httpx.Response]:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": name} for name in models]})
        name = json.loads(request.content)["model"]
        if only and name != only:
            message = "Tool calling with this model needs /v1/responses."
            return httpx.Response(400, json={"error": {"message": message}})
        return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "Ready"}}]}\n\ndata: [DONE]\n\n')

    return handle


def error(kind: str, message: str, status: int) -> httpx.Response:
    return httpx.Response(status, json={"type": "error", "error": {"type": kind, "message": message}})


# -- the key ---------------------------------------------------------------------------------------


async def test_one_key_is_all_it_takes_to_think_with_claude(nexus: Nexus, internet: Internet) -> None:
    internet.answers["api.anthropic.com"] = anthropic(
        "claude-opus-5-6", "claude-haiku-5-5", "claude-haiku-4-5-20251001"
    )
    assert await nexus.mind.choose("claude", CLAUDE) == {
        "works": True,
        "why": "",
        "problem": "",
        "label": "Claude Haiku 5.5",
    }
    chosen = nexus.settings.current.model
    assert (chosen.provider, chosen.url, chosen.name) == ("claude", "", "claude-haiku-5-5")
    status = await nexus.mind.status()
    assert (status["keys"], status["key_saved"], status["private"], status["ready"]) == (["claude"], True, False, True)
    asked = json.loads(internet.asked("api.anthropic.com", "/messages")[0].content)
    assert [tool["name"] for tool in asked["tools"]] == ["time_now"], "whether it can use tools is part of the question"
    assert asked["messages"][0]["content"][0]["text"] == "Answer with one word: ready.", (
        "and nothing of the user's is in it"
    )


@pytest.mark.parametrize(
    ("answer", "why", "said"),
    [
        (error("authentication_error", "invalid x-api-key", 401), "key", "invalid x-api-key"),
        (error("invalid_request_error", "Your credit balance is too low.", 400), "credit", "credit balance is too low"),
        (error("billing_error", "Payment needed.", 402), "credit", "Payment needed."),
        (error("overloaded_error", "Overloaded", 529), "busy", "Overloaded"),
    ],
)
async def test_the_card_is_told_why_a_key_does_not_work(
    nexus: Nexus, internet: Internet, answer: httpx.Response, why: str, said: str
) -> None:
    internet.answers["api.anthropic.com"] = anthropic(refuses=answer)
    found = await nexus.mind.choose("claude", CLAUDE)
    assert (found["works"], found["why"]) == (False, why) and said in found["problem"]
    status = await nexus.mind.status()
    assert status["provider"] == "claude" and status["key_saved"], "everything is saved, whatever came back"
    assert status["resting"]["why"] == why
    internet.answers["api.anthropic.com"] = anthropic("claude-haiku-5-5")
    assert (await nexus.mind.again())["works"] is True
    assert (await nexus.mind.status())["resting"] is None


async def test_a_key_saved_without_a_line_works_as_soon_as_there_is_one(nexus: Nexus, internet: Internet) -> None:
    for provider, key in (("claude", CLAUDE), ("openai", "sk-proj-test-key"), ("gemini", "AIzaTestKey")):
        found = await nexus.mind.choose(provider, key)
        assert (found["works"], found["why"]) == (False, "offline")
        assert nexus.mind.model is not None, "the usual model of the service is there"


async def test_a_key_only_ever_goes_to_the_service_that_made_it(nexus: Nexus, internet: Internet) -> None:
    internet.answers = {
        "api.anthropic.com": anthropic("claude-haiku-5-5"),
        "api.openai.com": openai("gpt-6-luna"),
        "generativelanguage.googleapis.com": openai("models/gemini-3.8-flash"),
        "api.example.com": openai("one"),
        "api.other.com": openai("two"),
    }
    keys = {
        "api.anthropic.com": CLAUDE,
        "api.openai.com": "sk-proj-openai",
        "generativelanguage.googleapis.com": "AIzaGemini",
        "api.example.com": "example-key",
        "api.other.com": "other-key",
    }
    assert (await nexus.mind.choose("claude", CLAUDE))["works"]
    assert (await nexus.mind.choose("openai", "sk-proj-openai"))["works"]
    assert (await nexus.mind.choose("gemini", "AIzaGemini"))["works"]
    assert (await nexus.mind.choose("service", "example-key", "https://api.example.com/v1", "one"))["works"]
    assert (await nexus.mind.choose("service", "other-key", "https://api.other.com/v1", "two"))["works"]
    # Back again without typing anything: each still has its own. A new address has none.
    for provider, url, name in (("claude", "", ""), ("service", "api.example.com/v1", "one")):
        assert (await nexus.mind.choose(provider, "", url, name))["works"]
    for request in internet.seen:
        for host, key in keys.items():
            assert (key in str(dict(request.headers))) == (host == request.url.host), f"{host} at {request.url}"
    before = len(internet.seen)
    with pytest.raises(ValueError, match="This is a key for Claude"):
        await nexus.mind.choose("openai", CLAUDE)
    with pytest.raises(ValueError, match="This is a key for Claude"):
        await nexus.mind.choose("service", CLAUDE, "https://api.example.com/v1", "one")
    assert len(internet.seen) == before


async def test_a_sensible_model_is_picked_and_one_that_cannot_use_tools_is_passed_over(
    nexus: Nexus, internet: Internet
) -> None:
    internet.answers["api.openai.com"] = openai(
        "gpt-6.2-sol", "gpt-7-luna", "gpt-6-luna", "gpt-6-luna-2026-09-22", "gpt-image-2", only="gpt-6-luna"
    )
    assert (await nexus.mind.choose("openai", "sk-proj-test"))["works"]
    assert nexus.settings.current.model.name == "gpt-6-luna"
    # And another one of the list, picked by the user, stays.
    assert (await nexus.mind.choose("openai", name="gpt-6.2-sol"))["why"] == "request"
    assert nexus.settings.current.model.name == "gpt-6.2-sol"


def test_the_quick_model_of_each_service_comes_first() -> None:
    claude = ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-haiku-4-5-20251001"]
    assert sensible("claude", claude) == ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]
    openai = [
        "gpt-5.4-mini",
        "gpt-5.6-luna",
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-5-codex",
        "chat-latest",
        "gpt-realtime-2",
    ]
    assert sensible("openai", openai) == ["gpt-6-luna", "gpt-5.6-luna", "gpt-5.4-mini"]
    gemini = ["gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-3-pro-image-preview"]
    assert sensible("gemini", gemini) == ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-3.1-flash-lite"]
    assert sensible("service", ["b", "a"]) == ["a", "b"], "of another service nothing is known"


async def test_the_address_of_a_service_nexus_knows_is_that_service(nexus: Nexus, internet: Internet) -> None:
    internet.answers["api.anthropic.com"] = anthropic("claude-haiku-5-5")
    assert (await nexus.mind.choose("service", CLAUDE, "https://api.anthropic.com/v1/", "claude-haiku-5-5"))["works"]
    assert nexus.settings.current.model.provider == "claude" and isinstance(nexus.mind.model, Claude)


def test_an_address_is_taken_the_way_people_write_it() -> None:
    assert address_of(" api.example.com/v1/ ") == "https://api.example.com/v1"
    assert address_of("https://api.example.com/v1/chat/completions") == "https://api.example.com/v1"
    assert address_of("http://localhost:1234/v1") == "http://localhost:1234/v1"
    assert address_of("http://192.168.1.20:1234/v1") == "http://192.168.1.20:1234/v1"
    for wrong in ("", "ftp://api.example.com", "https://", "http://api.example.com/v1"):
        with pytest.raises(ValueError, match="address"):
            address_of(wrong)
    assert key_name("service", "https://api.example.com/v1") != key_name("service", "https://api.other.com/v1")
    assert (service_at("https://API.anthropic.com/v1"), service_at("https://x.com")) == ("claude", "service")
    assert [whose(key) for key in (CLAUDE, "sk-proj-1", "AIzaX", "sk-something")] == ["claude", "openai", "gemini", ""]


async def test_without_its_key_a_service_thinks_no_longer(nexus: Nexus, internet: Internet) -> None:
    internet.answers["api.anthropic.com"] = anthropic("claude-haiku-5-5")
    await nexus.mind.choose("claude", CLAUDE)
    await nexus.mind.forget_key()
    status = await nexus.mind.status()
    assert (status["provider"], status["keys"], nexus.mind.model) == ("none", [], None)


# -- what 0.6 left behind --------------------------------------------------------------------------


def _saved_by_06(tmp_path: Path, key: str, **model: str) -> Nexus:
    """NEXUS after the update, on a computer where 0.6 had saved a key and these settings."""
    home = tmp_path / "data"
    home.mkdir(parents=True)
    database = Database(home / "nexus.sqlite3")
    SettingsTable(database).set("settings", {"trust": "full", "trust_chosen": True, "written": 7, "model": model})
    database.close()
    return build(home, host=FakeHost(), hands=FakeHands(), web=FakeWeb())


@pytest.mark.parametrize(
    "model",
    [
        # As it was meant to be used, and as it happened: only the key was saved, never the address beside it.
        {"provider": "openai", "url": "https://api.anthropic.com/v1/", "name": "claude-haiku-5-5"},
        {"provider": "openai", "url": "", "name": ""},
        {"provider": "openai", "url": "https://api.example.com/v1", "name": "some-model"},
    ],
)
async def test_a_key_of_anthropic_becomes_the_claude_choice_whatever_stands_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, internet: Internet, model: dict[str, str]
) -> None:
    internet.answers["api.anthropic.com"] = anthropic("claude-haiku-5-5")
    kept = {"model_key": CLAUDE}
    monkeypatch.setattr("keyring.get_password", lambda _, name: kept.get(name))
    monkeypatch.setattr("keyring.set_password", lambda _, name, value: kept.__setitem__(name, value))
    monkeypatch.setattr("keyring.delete_password", lambda _, name: kept.pop(name, None))
    nexus = _saved_by_06(tmp_path, CLAUDE, **model)
    assert kept == {"claude_key": CLAUDE}, "it moved, and is not left behind under the old name"
    assert nexus.settings.current.model.provider == "claude"
    assert isinstance(nexus.mind.model, Claude)
    reply = await nexus.operator.submit("What is the capital of Japan?")
    await nexus.operator.wait()
    assert nexus.conversations.messages(reply.conversation)[-1]["text"] == "Ready"
    assert {request.url.host for request in internet.seen} == {"api.anthropic.com"}
    nexus.database.close()


@pytest.mark.parametrize(
    ("key", "model", "moved", "provider"),
    [
        # The key of another service stays with the address it was saved for.
        ("example-key-1", {"provider": "openai", "url": "https://api.example.com/v1", "name": "m"}, "service_key@api.example.com", "service"),
        ("example-key-1", {"provider": "openai", "url": "", "name": "gpt-4o"}, "openai_key", "openai"),
        ("AIzaKey", {"provider": "openai", "url": "https://generativelanguage.googleapis.com/v1beta/openai/", "name": "m"}, "gemini_key", "gemini"),
        # Whoever thinks on this computer goes on doing so: a key alone sends nothing anywhere.
        (CLAUDE, {"provider": "local", "url": "", "name": "mind-quick"}, "claude_key", "local"),
        (CLAUDE, {"provider": "none", "url": "", "name": ""}, "claude_key", "none"),
        # Nobody knows whose this one is, so nobody gets it.
        ("sk-of-nobody-knows", {"provider": "local", "url": "", "name": "mind-quick"}, "model_key", "local"),
    ],
)  # fmt: skip
def test_the_one_key_of_06_goes_to_whom_it_belongs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str, model: dict[str, str], moved: str, provider: str
) -> None:
    kept = {"model_key": key}
    monkeypatch.setattr("keyring.get_password", lambda _, name: kept.get(name))
    monkeypatch.setattr("keyring.set_password", lambda _, name, value: kept.__setitem__(name, value))
    monkeypatch.setattr("keyring.delete_password", lambda _, name: kept.pop(name, None))
    nexus = _saved_by_06(tmp_path, key, **model)
    assert kept == {moved: key} and nexus.settings.current.model.provider == provider
    nexus.database.close()


def test_the_choice_of_a_service_is_read_by_its_address() -> None:
    def read(url: str, written: int = 7) -> tuple[str, str]:
        found = readable({"written": written, "model": {"provider": "openai", "url": url, "name": "m"}}).model
        return found.provider, found.url

    assert read("https://api.anthropic.com/v1/") == ("claude", "")
    assert read("https://api.openai.com/v1") == read("") == ("openai", "")
    assert read("http://127.0.0.1:1234/v1") == ("service", "http://127.0.0.1:1234/v1")
    assert read("", 8) == ("openai", ""), "written by this version it means what it says"


# -- the model that stands in ------------------------------------------------------------------------


class House:
    """NEXUS with a service, and a model on this computer that can stand in for it."""

    def __init__(self, folder: Path, spare: bool = True) -> None:
        self.service, self.spare, self.now, host = ScriptedService(), ScriptedModel(), 0.0, FakeHost()
        self.nexus = build(
            folder,
            host=host,
            applications=host.applications(),
            hands=FakeHands(),
            web=FakeWeb(),
            model=self.service,
            spare=self.spare if spare else None,
        )
        self.nexus.settings.update({"trust": "full", "trust_chosen": True})
        self.nexus.mind._clock = lambda: self.now
        self.chat: str | None = None

    def plays(self, *service: Any, spare: tuple[Any, ...] = ()) -> None:
        self.service.script, self.spare.script = list(service), list(spare)

    async def ask(self, text: str, channel: str = "typed") -> dict[str, Any]:
        reply = await self.nexus.operator.submit(text, None, channel)  # type: ignore[arg-type]
        await self.nexus.operator.wait()
        self.plan = self.nexus.operator.finished(str(reply.plan["id"])) if reply.plan else None
        return self.nexus.conversations.messages(reply.conversation)[-1]


@pytest.fixture
async def house(tmp_path: Path) -> AsyncIterator[House]:
    made = House(tmp_path / "data")
    yield made
    made.nexus.database.close()


@pytest.fixture
async def alone(tmp_path: Path) -> AsyncIterator[House]:
    """The same, with no model on this computer."""
    made = House(tmp_path / "data", spare=False)
    yield made
    made.nexus.database.close()


@pytest.mark.parametrize(
    ("why", "english", "seconds"),
    [
        ("credit", "Claude has no credit left.", 3600),
        ("key", "Claude does not accept the key.", 3600),
        ("busy", "Claude is too busy right now.", 60),
        ("offline", "I cannot reach Claude right now.", 60),
        ("other", "Claude did not answer.", 60),
    ],
)
async def test_the_model_on_this_computer_stands_in_for_each_reason(
    house: House, why: Why, english: str, seconds: int
) -> None:
    house.plays(ModelError("x", why), "Tokyo, says Claude.", spare=("Tokyo.", "Paris.", "Rome."))
    said = await house.ask("What is the capital of Japan?")
    assert (said["text"], said["data"]["by"]) == ("Tokyo.", "Scripted model")
    assert said["data"]["notice"] == f"{english} {LOCAL}"
    assert house.plan is not None and house.plan.state is PlanState.COMPLETED
    # It is not asked again at every request, and the user is not told again at every answer.
    house.now = seconds - 1
    said = await house.ask("What is the capital of France?")
    assert said["text"] == "Paris." and "notice" not in said["data"] and len(house.service.asked) == 1
    # After that it is, by itself.
    house.now = seconds + 1
    said = await house.ask("What is the capital of Japan?")
    assert (said["text"], said["data"]["by"]) == ("Tokyo, says Claude.", "Claude Haiku 5.5")
    assert len(house.service.asked) == 2 and "notice" not in said["data"]


async def test_the_same_reason_an_hour_later_is_not_told_again(house: House) -> None:
    house.plays(CREDIT, CREDIT, "Back.", CREDIT, spare=("One.", "Two.", "Three."))
    assert "notice" in (await house.ask("What is the capital of Japan?"))["data"]
    house.now += 3601
    assert "notice" not in (await house.ask("What is the capital of Japan?"))["data"], "nothing has changed since"
    house.now += 3601
    assert (await house.ask("What is the capital of Japan?"))["text"] == "Back."
    assert "notice" in (await house.ask("What is the capital of Japan?"))["data"], "it worked in between"


async def test_a_task_that_goes_to_the_spare_goes_on_where_it_was_and_ends_there(house: House, home: Path) -> None:
    write: list[Use] = [("files.write", {"path": "Desktop/one.txt", "text": "1"})]
    look: list[Use] = [("files.list", {"path": "Desktop"})]
    busy = ModelError("Claude answered with an error (529): Overloaded", "busy")
    house.plays(write, look, busy, "never asked", spare=([("files.read", {"path": "Desktop/one.txt"})], "It says 1."))
    said = await house.ask("write 1 into one.txt on my desktop, look at the folder and read it back to me")
    assert said["text"] == "It says 1." and said["data"]["notice"].startswith("Claude is too busy")
    assert house.plan is not None
    assert [step.tool for step in house.plan.steps] == ["files.write", "files.list", "files.read"], "nothing twice"
    assert len(house.service.asked) == 3, "the third round failed, and the service was not asked again in this task"
    first = house.spare.asked[0]
    assert [turn["role"] for turn in first[-5:]] == ["user", "assistant", "tool", "assistant", "tool"]
    assert "one.txt" in first[-1]["content"], "it was told what was done and found before it came"
    assert "There are three kinds of requests." in first[0]["content"], "and has the instructions a small model needs"
    assert "There are three kinds of requests." not in house.service.asked[0][0]["content"]


async def test_an_error_after_some_words_were_shown_is_told_and_the_next_request_goes_to_the_spare(
    house: House,
) -> None:
    house.plays(["The capital ", CREDIT], spare=("Paris.",))
    said = await house.ask("What is the capital of Japan?")
    assert said["text"].startswith("Claude has no credit left. Plain orders still work") and not house.spare.asked
    said = await house.ask("What is the capital of France?")
    assert said["text"] == "Paris." and said["data"]["notice"].startswith("Claude has no credit left.")
    assert len(house.service.asked) == 1


async def test_a_spoken_request_hears_first_why_it_takes_longer(house: House) -> None:
    house.plays(CREDIT, spare=("Tokyo is the capital.",))
    reply = await house.nexus.operator.submit("What is the capital of Japan?", None, "voice")
    await house.nexus.operator.wait()
    assert reply.plan is not None
    ahead = house.nexus.operator.telling(str(reply.plan["id"]))
    assert ahead[0] == f"Claude has no credit left. {LOCAL}"
    said = house.nexus.conversations.messages(reply.conversation)[-1]
    assert said["text"] == "Tokyo is the capital.", "and the answer itself is only the answer"


def test_in_darija_it_is_said_the_way_he_wrote_it() -> None:
    first = say("service.credit", Language.DARIJA, name="Claude")
    assert f"{first} {say('service.spare', Language.DARIJA)}" == (
        "L-credit dyal Claude sala. Daba kanjawbek b l-model li f l-PC, w ghadi ykoun t9il chwiya."
    )


async def test_with_nobody_to_stand_in_the_reason_is_told_and_the_service_is_asked_each_time(alone: House) -> None:
    """Whoever chose a service wants that one to think. No other model is offered, and it is not left alone for an hour."""
    alone.plays(CREDIT, CREDIT, CREDIT)
    said = await alone.ask("What is the capital of Japan?")
    assert said["text"].startswith("Claude has no credit left. Plain orders still work")
    assert "credit balance is too low" in said["text"], "with the reason of the service"
    assert "offer" not in said["data"]
    again = await alone.ask("What is the capital of France?")
    assert again["text"] == said["text"] and len(alone.service.asked) == 2
    heard = await alone.ask("What is the capital of France?", "voice")
    assert heard["text"] == say("service.credit", Language.ENGLISH, name="Claude") + " " + say(
        "service.nobody", Language.ENGLISH
    ), "aloud, without what the service wrote"
    # And plain orders do still work.
    await alone.ask("open Spotify")
    host = alone.nexus.box.host
    assert isinstance(host, FakeHost) and host.opened == ["spotify"]


async def test_what_a_service_will_not_answer_is_not_handed_to_the_spare(house: House) -> None:
    house.plays(Declined("Claude would not answer this."), "Fine.")
    said = await house.ask("tell me something you would rather not")
    assert said["text"].startswith("Claude would not answer this one.") and not house.spare.asked
    assert house.plan is not None and house.plan.state is PlanState.COMPLETED
    assert (await house.ask("tell me something else"))["text"] == "Fine.", "and it is asked again at once"


async def test_try_again_ends_the_rest(house: House) -> None:
    house.plays(CREDIT, "ready", "Tokyo.", spare=("From here.",))
    await house.ask("What is the capital of Japan?")
    assert (await house.nexus.mind.status())["resting"]["seconds"] == 3600
    assert (await house.nexus.mind.again())["works"] is True
    assert (await house.ask("What is the capital of Japan?"))["text"] == "Tokyo."


async def test_a_new_key_ends_the_rest(nexus: Nexus, internet: Internet) -> None:
    internet.answers["api.anthropic.com"] = anthropic(refuses=error("authentication_error", "invalid x-api-key", 401))
    await nexus.mind.choose("claude", CLAUDE)
    assert nexus.mind.resting is not None
    internet.answers["api.anthropic.com"] = anthropic("claude-haiku-5-5")
    assert (await nexus.mind.choose("claude", f"{CLAUDE}-two"))["works"] and nexus.mind.resting is None


# -- a strong model is not treated like a small one ------------------------------------------------------

KEPT = [
    (
        "Write a Python function that deletes a file",
        "```python\nimport os\n\ndef delete(path):\n    os.remove(path)\n```",
    ),
    ("Write a regex that finds a file extension", "You can use `\\.([a-z0-9]+)$` with the flag `i`."),
    (
        "Create a study plan for my project",
        "Week 1: read.\nWeek 2: build.\n\nWould you like me to make it more detailed?",
    ),
    ("Can you read my WhatsApp messages?", "I don't have access to WhatsApp. I can open WhatsApp Web for you."),
    ("Order me a pizza", "I can't place an order for you, but I can open Glovo so you can choose."),
    ("Who will win the match tonight?", "I can't know that before it is played."),
    ("شنو رأيك فالبروجي ديالي؟", "I can't judge it without seeing it. Which project do you mean?"),
]


@pytest.mark.parametrize(("asked", "answer"), KEPT)
async def test_a_good_answer_of_a_strong_model_is_kept_on_the_first_try(house: House, asked: str, answer: str) -> None:
    house.plays(answer)
    said = await house.ask(asked)
    assert said["text"].split() == answer.split() and len(house.service.asked) == 1


@pytest.mark.parametrize(("asked", "answer"), KEPT)
async def test_the_same_answers_make_a_small_model_look_again(tmp_path: Path, asked: str, answer: str) -> None:
    small = ScriptedModel(answer, answer)
    nexus = build(tmp_path / "data", host=FakeHost(), hands=FakeHands(), web=FakeWeb(), model=small)
    await nexus.operator.submit(asked)
    await nexus.operator.wait()
    assert len(small.asked) == 2 and "Do this now: call the right tool first" in small.asked[1][-1]["content"]
    nexus.database.close()


async def test_a_strong_model_is_told_little_and_asked_plainly(house: House) -> None:
    house.plays("Tokyo.")
    await house.ask("What is the capital of Japan?")
    [turns] = house.service.asked
    brief = turns[0]["content"]
    # The folder of a test has a long name, and on a Mac a very long one.
    assert len(brief.replace(str(house.nexus.box.places.home), "~")) < 2600
    assert "You are NEXUS" in brief and "REFUSED" in brief
    for crutch in ("Never say that you cannot answer", "Do not do it in your head", "shell_run", "files_folder"):
        assert crutch not in brief
    assert turns[-1]["content"].endswith(
        "unless a long text is asked for.\n\n[In front on my screen: mail, “Draft - Mail”. Behind it: chrome.]\n\n"
        "What is the capital of Japan?"
    )
    assert "call the right tool now" not in turns[-1]["content"]


@pytest.mark.parametrize(
    ("asked", "channel", "letters"),
    [
        ("chno hia l3asima dyal l'Japon?", "typed", "Moroccan Darija in Latin letters"),
        ("شنو هي العاصمة ديال اليابان؟", "typed", "Moroccan Darija in Arabic letters"),
        # The voice was made for Arabic letters, and says them better than Latin ones that went through a table.
        ("chno hia l3asima dyal l'Japon?", "voice", "Moroccan Darija in Arabic letters"),
    ],
)
async def test_a_strong_model_answers_in_darija_and_not_by_way_of_french(
    house: House, asked: str, channel: str, letters: str
) -> None:
    house.plays("Tokyo.")
    await house.ask(asked, channel)
    [turns] = house.service.asked
    assert turns[-1]["content"].endswith(f"\n\n{asked}"), "as it was written, with no French beside it"
    assert letters in turns[-1]["content"] and "French" not in turns[-1]["content"].partition(", with French")[0]
    assert house.service.manner == [(channel == "voice", False)]


@pytest.mark.parametrize(
    ("asked", "tries"),
    [("make a folder called Work on my desktop with my notes in it", 2), ("what did you make for me before?", 1)],
)
async def test_done_is_never_said_by_any_model_over_nothing(house: House, asked: str, tries: int) -> None:
    house.plays("I have created the folder Work.", "I have created the folder Work.")
    said = await house.ask(asked)
    assert len(house.service.asked) == tries
    if tries == 2:
        assert said["text"] == "Nothing was done yet. Say it once more, in other words."
        assert house.service.asked[1][-1]["content"].startswith("No tool has changed anything in this task.")
    else:
        assert said["text"].strip() == "I have created the folder Work.", "it speaks of what was done earlier"


async def test_a_strong_model_may_say_why_it_did_not_work(house: House, home: Path) -> None:
    (home / "Desktop" / "todo.txt").mkdir()
    write: list[Use] = [("files.write", {"path": "Desktop/todo.txt", "text": "milk"})]
    house.plays(
        write, "There is a folder of that name.", "A folder is called todo.txt already. Shall I use another name?"
    )
    said = await house.ask("put milk in a todo file on my desktop, please")
    assert said["text"].startswith("One step did not work:")
    assert said["text"].endswith("A folder is called todo.txt already. Shall I use another name?")
    house.plays(write, "Done!", "I have created the file todo.txt.")
    said = await house.ask("put milk in a todo file on my desktop, please")
    assert said["text"].startswith("One step did not work:") and "I have created" not in said["text"]


async def test_the_last_word_of_a_task_is_asked_for_with_the_same_tools(house: House) -> None:
    """A thought is signed together with the tools, and what was read is cached with them, so they stay where they are."""
    from nexus.application.agent import MAX_ROUNDS, MAX_ROUNDS_STRONG

    assert MAX_ROUNDS_STRONG > MAX_ROUNDS, "work in a project takes longer than a small model stays on the way"
    looks = [[("files.list", {"path": "documents", "pattern": f"*{number}"})] for number in range(MAX_ROUNDS_STRONG)]
    house.plays(*looks, "I looked everywhere.")
    await house.ask("look for something in my documents, however long it takes")
    assert house.service.manner[-1] == (False, True) and house.service.offered[-1] == house.service.offered[0] != []


# -- without anybody to think ------------------------------------------------------------------------------


@pytest.mark.parametrize("asked", ["What is the capital of Japan?", "what does my report say about tea?"])
async def test_a_question_without_a_model_says_where_to_get_one(nexus: Nexus, tmp_path: Path, asked: str) -> None:
    """Somebody had saved a key and no address, asked for the capital of Japan, and was told to add a folder."""
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "report.md").write_text(
        "# Report\n\nThe capital of Japan is Tokyo. My report is about tea.\n"
    )
    nexus.settings.update({"file_roots": [str(tmp_path / "notes")], "model": {"provider": "openai"}})
    await nexus.mind.reconfigure()
    await nexus.knowledge.index()
    said = (await nexus.operator.submit(asked)).message["text"]
    assert said.startswith("I need a language model for that.") and "Who thinks" in said


@pytest.mark.parametrize(
    ("trust", "model", "says", "never"),
    [
        ("full", True, ["files", "commands", "web", "only before what cannot be undone"], ["shown before it runs"]),
        ("ask", True, ["files", "commands", "web", "wait for your yes"], ["cannot be undone"]),
        ("read", True, ["I may only look"], ["cannot be undone"]),
        ("full", False, ["choose a model in Settings"], ["commands"]),
    ],
)
async def test_what_it_can_do_is_answered_from_its_real_state(
    tmp_path: Path, trust: str, model: bool, says: list[str], never: list[str]
) -> None:
    there = ScriptedService() if model else None
    nexus = build(tmp_path / "data", host=FakeHost(), hands=FakeHands(), web=FakeWeb(), model=there)
    nexus.settings.update({"trust": trust, "trust_chosen": True})
    said = (await nexus.operator.submit("What can you do?")).message["text"]
    assert all(part in said for part in says) and not any(part in said for part in never), said
    assert there is None or not there.asked
    nexus.database.close()


async def test_where_the_words_go_is_told_as_it_is(house: House, nexus: Nexus) -> None:
    said = (await house.nexus.operator.submit("is my data private?")).message["text"]
    assert "go to Claude" in said and not house.service.asked
    here = (await nexus.operator.submit("is my data private?")).message["text"]
    assert here.startswith("Everything runs on this computer.")


# -- names --------------------------------------------------------------------------------------------------


async def test_settings_of_an_unknown_provider_are_refused(tmp_path: Path) -> None:
    store = SettingsStore(SettingsTable(Database(None)))
    with pytest.raises(ValueError, match="provider"):
        store.update({"model": {"provider": "somebody"}})


def test_a_service_is_named_by_what_it_is_called() -> None:
    assert (
        OpenAICompatible("https://api.openai.com/v1", "gpt-6-luna", "k", called="OpenAI").label == "OpenAI · gpt-6-luna"
    )
    assert OpenAICompatible("https://api.example.com/v1", "m", "k").called == "api.example.com"


async def test_the_model_on_this_computer_stands_in_only_for_somebody_who_wants_that(
    nexus: Nexus, monkeypatch: pytest.MonkeyPatch
) -> None:
    mind = nexus.mind
    monkeypatch.setattr(mind, "_fixed", None)
    monkeypatch.setattr(mind, "_here", lambda: [PACKS["mind-quick"]])
    nexus.settings.update({"model": {"provider": "claude"}})
    mind._secrets.set(key_name("claude", ""), CLAUDE)
    mind.configure()
    assert mind.model is not None and mind.spare is None and mind.to_get is None
    nexus.settings.update({"model": {"stand_in": True}})
    assert mind.spare is not None
