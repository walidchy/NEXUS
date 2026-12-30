"""Any server that speaks the OpenAI chat format: cloud services, LM Studio, llama.cpp.

They agree on the format and not on what goes with it. One refuses a temperature, one wants the limit of the answer
under another name, one wants its own notes back beside a call. So a service is sent only what is needed, and what it
refuses all the same is left out, once and for good.
"""

import json
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from nexus.providers import line
from nexus.providers.base import (
    THINKS,
    Call,
    Declined,
    Kept,
    LanguageModel,
    ModelError,
    Offer,
    Turn,
    as_messages,
    names_of,
    offered,
    patience,
    read_arguments,
    readable,
    refuse_errors,
    why_of,
)

DEFAULT_URL = "https://api.openai.com/v1"
_LIMITS = ("max_tokens", "max_completion_tokens")
# What can be left out of a request and still leave a request. The names of the two limits are swapped first.
_SPARE = ("temperature", "tool_choice", *_LIMITS)
# What NEXUS reads of a message. Whatever else a service puts beside a call is its own, and goes back with the call.
_READ = frozenset({"role", "content", "tool_calls", "refusal", "function_call", "audio", "annotations"})
_READ_OF_CALL = frozenset({"index", "id", "type", "function"})
_OURS = _READ | _READ_OF_CALL | {"tool_call_id", "name"}


@dataclass
class _Learned:
    """What one model at one address turned out to refuse or to want."""

    limit: str
    without: set[str] = field(default_factory=set)
    tried: set[str] = field(default_factory=set)
    added: dict[str, Any] = field(default_factory=dict)


# By address and model. It outlives a change of the settings, and is learned again after a start, by one refusal.
_LEARNED: dict[tuple[str, str], _Learned] = {}


class OpenAICompatible(LanguageModel):
    def __init__(
        self,
        url: str,
        name: str,
        key: str | None = None,
        embedder: str = "",
        label: str | None = None,
        extra: dict[str, Any] | None = None,
        client: httpx.AsyncClient | None = None,
        called: str = "",
    ) -> None:
        self._url, self._name, self._embedder, self._extra = (
            (url or DEFAULT_URL).rstrip("/"),
            name,
            embedder,
            extra or {},
        )
        host = urlsplit(self._url).hostname or ""
        self.private = host in {"127.0.0.1", "localhost", "::1"}
        self.needs_help = self.private
        self.label = label or f"{called or host} · {name}"
        self.called = called or (self.label if self.private else host)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._client = client or line.client(patience(self.private), headers, trust_env=not self.private)
        self._line = line.Line(self._client, f"{urlsplit(self._url).scheme}://{urlsplit(self._url).netloc}/")
        self.line = None if self.private else self._line.seen
        self._learned = _LEARNED.setdefault(
            (self._url, name), _Learned(_LIMITS[1] if host == "api.openai.com" else _LIMITS[0])
        )
        # What the service put beside a call, and beside the message the call came in, by the call.
        self._beside: Kept[dict[str, Any]] = Kept()
        self._around: Kept[dict[str, Any]] = Kept()

    async def ready(self) -> bool:
        if not self.private:
            return True  # it is not asked each time the window looks: how its last answer went is known
        try:
            (await self._client.get(f"{self._url}/models", timeout=6)).raise_for_status()
        except httpx.HTTPError:
            return False
        return True

    async def models(self) -> list[str]:
        """The names of the models that this key may use."""
        try:
            answer = (await self._client.get(f"{self._url}/models", timeout=15)).raise_for_status().json()
        except httpx.HTTPError as error:
            raise readable(error, self.called) from error
        except ValueError as error:
            raise ModelError(f"{self.called} sent an answer that cannot be read.") from error
        listed = answer.get("data", []) if isinstance(answer, dict) else answer
        # Gemini writes the folder of its models before each of them.
        return [str(model["id"]).removeprefix("models/") for model in listed if isinstance(model, dict)]

    async def prepare(self, opening: list[Turn], tools: list[Offer]) -> None:
        if self.private:
            await super().prepare(opening, tools)
        else:
            await self._line.open()

    async def reach(self) -> bool | None:
        return None if self.private else await self._line.open(anew=True)

    def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        if self.private:
            return self._converse(turns, tools, limit, last)
        return line.insisted(lambda: self._converse(turns, tools, limit, last), self._line.seen.was_lost)

    async def _converse(
        self, turns: list[Turn], tools: list[Offer], limit: int, last: bool
    ) -> AsyncIterator[str | Call]:
        names = names_of(tools)
        # A call arrives in fragments, by its place in the list: the name first, then its arguments.
        calls: dict[int, dict[str, Any]] = {}
        around: dict[str, Any] = {}
        ended, said, whole = "", False, self.private
        while True:
            body = self._body(turns, tools, limit, last)
            try:
                asked = self._client.stream("POST", f"{self._url}/chat/completions", json=body)
                # A server on this computer reads the whole request before it begins, which takes as long as it takes.
                async with asked if self.private else line.begun(asked) as answer:
                    self._line.used()
                    if answer.status_code in {400, 422}:
                        await answer.aread()
                        if self._learn(answer.text, body):
                            continue
                    await refuse_errors(answer, self.called)
                    async for row in answer.aiter_lines():
                        data = row.removeprefix("data:").strip()
                        whole = whole or data == "[DONE]"
                        if not row.startswith("data:") or data == "[DONE]":
                            continue
                        piece = json.loads(data)
                        if piece.get("error"):
                            raise self._inside(piece["error"])
                        choice = (piece.get("choices") or [{}])[0]
                        delta, ended = choice.get("delta") or {}, choice.get("finish_reason") or ended
                        if words := delta.get("content") or delta.get("refusal"):
                            said = True
                            yield words
                        for part in delta.get("tool_calls") or []:
                            _put_together(calls, part)
                        if not self.private:
                            _grow(around, {name: value for name, value in delta.items() if name not in _READ})
                break
            except httpx.HTTPError as error:
                raise readable(error, self.called) from error
            except ValueError as error:
                raise ModelError(f"{self.called} sent an answer that cannot be read.") from error
        if not whole and not ended:
            raise ModelError(f"{self.called} stopped in the middle of its answer.", "offline")
        if ended == "content_filter" and not said and not calls:
            raise Declined(f"{self.called} would not answer this.")
        first = True
        for place in sorted(calls):
            found = calls[place]
            beside = {} if self.private else found["beside"]
            # Two rounds may not have a call of the same name when something is kept by it.
            id = found["id"] or (f"call_{uuid.uuid4().hex[:12]}" if beside or around else f"call_{place}")
            if beside:
                self._beside[id] = beside
            if first and around:
                self._around[id] = around
            first = False
            arguments, unread = read_arguments(found["arguments"])
            call = Call(id=id, name=names.get(found["name"], found["name"]), arguments=arguments)
            if unread is not None:
                call["unread"] = unread
                if ended == "length":
                    call["cut"] = True
            yield call

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self._embedder:
            return None
        try:
            answer = await self._client.post(f"{self._url}/embeddings", json={"model": self._embedder, "input": texts})
            return [row["embedding"] for row in answer.raise_for_status().json()["data"]]
        except (httpx.HTTPError, KeyError):
            return None

    async def close(self) -> None:
        await self._client.aclose()

    # -- what is sent -------------------------------------------------------------------------

    def _body(self, turns: list[Turn], tools: list[Offer], limit: int, last: bool) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self._name, "messages": self._messages(turns), "stream": True}
        if self._learned.limit:
            body[self._learned.limit] = limit if self.private else limit + THINKS
        if self.private:
            # A small model wanders at the temperature it was published with. A service knows its own.
            body["temperature"] = 0.2
        if tools:
            body["tools"] = offered(tools)
            if last and not self.private:
                body["tool_choice"] = "none"
        body |= self._extra | self._learned.added
        return {name: value for name, value in body.items() if name not in self._learned.without}

    def _messages(self, turns: list[Turn]) -> list[dict[str, Any]]:
        messages = as_messages(turns)
        for message in messages:
            asked = message.get("tool_calls") or []
            for call in asked:
                call |= self._allowed(self._beside.get(call["id"]))
            if asked:
                message |= self._allowed(self._around.get(asked[0]["id"]))
        return messages

    def _allowed(self, notes: dict[str, Any] | None) -> dict[str, Any]:
        return {name: value for name, value in (notes or {}).items() if name not in self._learned.without}

    def _learn(self, said: str, body: dict[str, Any]) -> bool:
        """Whether the service named something that can be left out, or put another way. It is remembered."""
        learned = self._learned
        sent = {*body, *(name for message in body["messages"] for part in _parts(message) for name in part)}
        notes = sorted(sent - {*body} - _OURS)
        for name in (*_SPARE, *learned.added, *notes):
            if name not in sent or not re.search(rf"\b{re.escape(name)}\b", said):
                continue
            if name in _LIMITS:
                learned.tried.add(name)
                learned.limit = next((other for other in _LIMITS if other not in learned.tried), "")
            else:
                learned.without.add(name)
            return True
        if "tools" in body and "reasoning_effort" not in body and re.search(r"\breasoning_effort\b", said):
            # Some models use tools in this format only when they do not think first.
            learned.added["reasoning_effort"] = "none"
            return True
        return False

    def _inside(self, error: object) -> ModelError:
        """An error that came after a 200, in the middle of the answer."""
        said = str(error.get("message") or error) if isinstance(error, dict) else str(error)
        code = error.get("code") if isinstance(error, dict) else None
        why = why_of(code if isinstance(code, int) else 429, said)
        return ModelError(f"{self.called}: {said}", why)


def _parts(message: dict[str, Any]) -> list[dict[str, Any]]:
    return [message, *(message.get("tool_calls") or [])]


def _put_together(calls: dict[int, dict[str, Any]], part: dict[str, Any]) -> None:
    begun = calls.setdefault(int(part.get("index") or 0), {"id": "", "name": "", "arguments": "", "beside": {}})
    function = part.get("function") or {}
    begun["id"] = part.get("id") or begun["id"]
    begun["name"] += function.get("name") or ""
    written = function.get("arguments")
    begun["arguments"] += written if isinstance(written, str) else json.dumps(written or {})
    _grow(begun["beside"], {name: value for name, value in part.items() if name not in _READ_OF_CALL})


def _grow(whole: dict[str, Any], piece: dict[str, Any]) -> None:
    """Put the pieces of what a service sends beside its words together again, without knowing what they are."""
    for name, value in piece.items():
        if value is None:
            continue
        before = whole.get(name)
        if isinstance(before, str) and isinstance(value, str):
            whole[name] = before + value
        elif isinstance(before, list) and isinstance(value, list):
            whole[name] = [*before, *value]
        else:
            whole[name] = value
