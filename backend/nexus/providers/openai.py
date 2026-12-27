"""Any server that speaks the OpenAI chat format: cloud providers, LM Studio, llama.cpp."""

import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit

import httpx

from nexus.providers.base import (
    Call,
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
)

DEFAULT_URL = "https://api.openai.com/v1"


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
    ) -> None:
        self._url, self._name, self._embedder, self._extra = (
            (url or DEFAULT_URL).rstrip("/"),
            name,
            embedder,
            extra or {},
        )
        host = urlsplit(self._url).hostname or ""
        self.private = host in {"127.0.0.1", "localhost", "::1"}
        self.label = label or f"{host} · {name}"
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(patience(self.private), connect=5), headers=headers, trust_env=not self.private
        )

    async def ready(self) -> bool:
        try:
            (await self._client.get(f"{self._url}/models", timeout=6)).raise_for_status()
        except httpx.HTTPError:
            return False
        return True

    async def stream(
        self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600
    ) -> AsyncIterator[str]:
        body: dict[str, Any] = {
            "model": self._name,
            "messages": turns,
            "stream": True,
            "max_tokens": limit,
            "temperature": 0 if schema else 0.4,
            **self._extra,
        }
        if schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }
        try:
            async with self._client.stream("POST", f"{self._url}/chat/completions", json=body) as answer:
                answer.raise_for_status()
                async for line in answer.aiter_lines():
                    data = line.removeprefix("data:").strip()
                    if not line.startswith("data:") or data == "[DONE]":
                        continue
                    choices = json.loads(data).get("choices") or [{}]
                    yield (choices[0].get("delta") or {}).get("content") or ""
        except httpx.HTTPError as error:
            raise readable(error, self.label) from error

    async def converse(self, turns: list[Turn], tools: list[Offer], limit: int = 800) -> AsyncIterator[str | Call]:
        body: dict[str, Any] = {
            "model": self._name,
            "messages": as_messages(turns),
            "stream": True,
            "max_tokens": limit,
            "temperature": 0.2,
            **self._extra,
        }
        if tools:
            body["tools"] = offered(tools)
        names = names_of(tools)
        # A call arrives in fragments, by its place in the list: the name first, then its arguments.
        calls: dict[int, dict[str, str]] = {}
        try:
            async with self._client.stream("POST", f"{self._url}/chat/completions", json=body) as answer:
                answer.raise_for_status()
                async for line in answer.aiter_lines():
                    data = line.removeprefix("data:").strip()
                    if not line.startswith("data:") or data == "[DONE]":
                        continue
                    piece = json.loads(data)
                    if piece.get("error"):
                        raise ModelError(f"{self.label}: {_said(piece['error'])}")
                    delta = ((piece.get("choices") or [{}])[0]).get("delta") or {}
                    if delta.get("content"):
                        yield delta["content"]
                    for part in delta.get("tool_calls") or []:
                        begun = calls.setdefault(int(part.get("index") or 0), {"id": "", "name": "", "arguments": ""})
                        function = part.get("function") or {}
                        begun["id"] = part.get("id") or begun["id"]
                        begun["name"] += function.get("name") or ""
                        written = function.get("arguments")
                        begun["arguments"] += written if isinstance(written, str) else json.dumps(written or {})
        except httpx.HTTPError as error:
            raise readable(error, self.label) from error
        for place in sorted(calls):
            found = calls[place]
            arguments, unread = read_arguments(found["arguments"])
            call = Call(
                id=found["id"] or f"call_{place}",
                name=names.get(found["name"], found["name"]),
                arguments=arguments,
            )
            if unread is not None:
                call["unread"] = unread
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


def _said(error: object) -> str:
    return str(error.get("message") or error) if isinstance(error, dict) else str(error)
