"""A weak line to a service: what is tried again, what is not, and how soon the service is asked again.

NEXUS gave up on Claude for a whole minute after one lost connection, and said so aloud every time.
"""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from nexus.providers import line, mind
from nexus.providers.base import LanguageModel, ModelError, Turn
from nexus.providers.claude import Claude
from nexus.providers.openai import OpenAICompatible
from tests.test_brains import LOCAL, House, anthropic, error

ASKED: list[Turn] = [{"role": "user", "content": "hi"}]
LOST = httpx.ConnectError("lost")


class Service:
    """Answers with one thing after the other, and with the last one from then on."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers, self.seen = list(answers), list[httpx.Request]()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def ready() -> httpx.Response:
    return anthropic()(httpx.Request("POST", "https://api.anthropic.com/v1/messages"))


def claude(service: Callable[[httpx.Request], httpx.Response]) -> Claude:
    return Claude("sk-ant-test", client=httpx.AsyncClient(transport=httpx.MockTransport(service)))


async def said(model: LanguageModel) -> str:
    return "".join([piece async for piece in model.converse(ASKED, []) if isinstance(piece, str)])


@pytest.mark.parametrize(
    "lost",
    [
        [LOST],
        [LOST, httpx.ReadTimeout("slow"), httpx.RemoteProtocolError("gone")],
        [error("overloaded_error", "Overloaded", 529)],
    ],
)
async def test_what_was_lost_before_the_first_word_is_sent_again(lost: list[Any]) -> None:
    service = Service(*lost, ready())
    assert await said(claude(service)) == "Ready"
    assert len(service.seen) == len(lost) + 1


async def test_it_ends_when_the_line_is_really_gone() -> None:
    service = Service(LOST)
    with pytest.raises(ModelError) as caught:
        await said(claude(service))
    assert caught.value.why == "offline" and len(service.seen) == 1 + len(line.PAUSES)


@pytest.mark.parametrize(
    "answer",
    [
        error("authentication_error", "invalid x-api-key", 401),
        error("invalid_request_error", "Your credit balance is too low.", 400),
        httpx.Response(429, headers={"retry-after": "30"}, json={"error": {"message": "Too many requests"}}),
    ],
)
async def test_a_no_is_not_asked_for_twice(answer: httpx.Response) -> None:
    service = Service(answer, ready())
    with pytest.raises(ModelError):
        await said(claude(service))
    assert len(service.seen) == 1


async def test_after_the_first_word_nothing_is_sent_again_by_itself() -> None:
    """The words were shown or said already. Who shows them has to take them back first."""
    begun = "".join(ready().text.splitlines(keepends=True)[:6])
    service = Service(httpx.Response(200, text=begun), ready())
    heard = []

    async def listen() -> None:
        async for piece in claude(service).converse(ASKED, []):
            heard.append(piece)

    with pytest.raises(ModelError) as caught:
        await listen()
    assert heard == ["Ready"] and caught.value.why == "offline" and len(service.seen) == 1


async def test_an_answer_that_does_not_begin_is_asked_for_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(line, "BEGINS", 0.05)
    asked = 0

    async def handle(request: httpx.Request) -> httpx.Response:
        nonlocal asked
        asked += 1
        if asked == 1:
            await asyncio.sleep(30)
        return ready()

    model = Claude("sk-ant-test", client=httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    assert await said(model) == "Ready" and asked == 2


@pytest.mark.parametrize("which", ["claude", "openai"])
async def test_the_line_is_opened_ahead_with_nothing_in_it(which: str) -> None:
    service = Service(httpx.Response(404))
    client = httpx.AsyncClient(transport=httpx.MockTransport(service), headers={"Authorization": "Bearer sk-secret"})
    model: LanguageModel = (
        Claude("sk-secret", client=client)
        if which == "claude"
        else OpenAICompatible("https://api.example.com/v1", "x", "sk-secret", client=client)
    )
    await model.prepare([{"role": "system", "content": "the instructions"}], [])
    asked = service.seen[0]
    assert (asked.method, asked.url.path, asked.content) == ("HEAD", "/", b"")
    assert "sk-secret" not in json.dumps(dict(asked.headers))
    await model.prepare([], [])
    assert len(service.seen) == 1, "it is open already"
    assert await model.reach() and len(service.seen) == 2, "whether it is still there is another question"


async def test_a_model_on_this_computer_has_no_line() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise LOST

    client = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    model = OpenAICompatible("http://127.0.0.1:1234/v1", "x", client=client)
    assert await model.reach() is None
    with pytest.raises(ModelError):
        await said(model)


# -- and what is made of it ----------------------------------------------------------------------------


@pytest.fixture
async def house(tmp_path: Path) -> Any:
    made = House(tmp_path / "data")
    yield made
    await made.nexus.mind.close()
    made.nexus.database.close()


async def test_a_line_that_is_back_is_used_at_once(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mind, "_LOOKS", (0.01, 0.01, 0.01, 0.01))
    there = iter([False, False, True])

    async def reach() -> bool:
        return next(there)

    monkeypatch.setattr(house.service, "reach", reach)
    news: list[bool] = []
    house.nexus.mind.is_back = lambda: news.append(True)
    house.plays(ModelError("x", "offline"), "Paris, says Claude.", spare=("Tokyo.",))
    assert (await house.ask("What is the capital of Japan?"))["text"] == "Tokyo."
    for _ in range(100):
        if news:
            break
        await asyncio.sleep(0.01)
    assert news and house.nexus.mind.resting is None, "and not a minute later"
    assert (await house.ask("What is the capital of France?"))["text"] == "Paris, says Claude."


async def test_a_line_that_only_seems_to_be_back_is_left_alone_for_the_minute(
    house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks = 0

    async def reach() -> bool:
        nonlocal looks
        looks += 1
        return True

    monkeypatch.setattr(house.service, "reach", reach)
    house.plays(*[ModelError("x", "offline")] * 3, spare=("One.", "Two.", "Three."))
    for _ in range(3):
        await house.ask("What is the capital of Japan?")
        await asyncio.sleep(0.02)
    assert looks == 2 and house.nexus.mind.resting is not None


async def test_it_is_said_once_in_half_an_hour(house: House) -> None:
    """The line went and came back, and NEXUS spoke of it every time."""
    offline = ModelError("x", "offline")
    house.plays(offline, "Back.", offline, "Back.", offline, spare=("One.", "Two.", "Three."))
    first = await house.ask("What is the capital of Japan?")
    assert first["data"]["notice"] == f"I cannot reach Claude right now. {LOCAL}"
    house.now += 61
    assert (await house.ask("What is the capital of Japan?"))["text"] == "Back."
    again = await house.ask("What is the capital of Japan?")
    assert again["text"] == "Two." and "notice" not in again["data"]
    assert again["data"]["by"] == "Scripted model", "who answered is still written beside it"
    house.now += 1801
    assert (await house.ask("What is the capital of Japan?"))["text"] == "Back."
    assert "notice" in (await house.ask("What is the capital of Japan?"))["data"]


async def test_an_answer_that_broke_off_is_taken_back_and_asked_for_once_more(
    house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = house.service.converse
    broke = False

    async def converse(*given: Any, **more: Any) -> Any:
        nonlocal broke
        if not broke:
            broke = True
            yield "The capital of Jap"
            raise ModelError("Claude stopped in the middle of its answer.", "offline")
        async for piece in whole(*given, **more):
            yield piece

    monkeypatch.setattr(house.service, "converse", converse)
    house.plays("Tokyo.", spare=("never asked",))
    said = await house.ask("What is the capital of Japan?")
    assert (said["text"], said["data"]["by"]) == ("Tokyo.", "Claude Haiku 5.5") and "notice" not in said["data"]
