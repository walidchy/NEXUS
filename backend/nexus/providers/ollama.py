"""Ollama: models that already run on this computer or on the local network."""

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

DEFAULT_URL = "http://127.0.0.1:11434"


class Ollama(LanguageModel):
    def __init__(self, url: str, name: str, embedder: str = "", client: httpx.AsyncClient | None = None) -> None:
        self._url, self._name, self._embedder = (url or DEFAULT_URL).rstrip("/"), name, embedder
        self.label = f"Ollama · {name}"
        self.private = urlsplit(self._url).hostname in {"127.0.0.1", "localhost", "::1"}
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(patience(self.private), connect=3), trust_env=False
        )

    async def models(self) -> list[str]:
        try:
            answer = (await self._client.get(f"{self._url}/api/tags", timeout=3)).raise_for_status().json()
        except httpx.HTTPError as error:
            raise readable(error, "Ollama") from error
        return sorted(model["name"] for model in answer.get("models", []))

    async def ready(self) -> bool:
        try:
            names = await self.models()
        except ModelError:
            return False
        return self._name in names or f"{self._name}:latest" in names

    async def stream(
        self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600
    ) -> AsyncIterator[str]:
        body: dict[str, Any] = {
            "model": self._name,
            "messages": turns,
            "stream": True,
            "think": False,
            "options": {"num_predict": limit, "temperature": 0 if schema else 0.4},
        }
        if schema:
            body["format"] = schema
        try:
            async with self._client.stream("POST", f"{self._url}/api/chat", json=body) as answer:
                answer.raise_for_status()
                async for line in answer.aiter_lines():
                    if line.strip():
                        piece = json.loads(line)
                        if piece.get("error"):
                            raise ModelError(f"Ollama: {piece['error']}")
                        yield piece.get("message", {}).get("content", "")
        except httpx.HTTPError as error:
            raise readable(error, "Ollama") from error

    async def converse(self, turns: list[Turn], tools: list[Offer], limit: int = 800) -> AsyncIterator[str | Call]:
        messages = as_messages(turns, spelled=False)
        for message in messages:
            if message["role"] == "tool":
                # Ollama names the tool a result belongs to, and has no identifiers for calls.
                message["tool_name"] = message.pop("name")
                message.pop("tool_call_id")
            for call in message.get("tool_calls") or []:
                call.pop("id")
        body: dict[str, Any] = {
            "model": self._name,
            "messages": messages,
            "stream": True,
            "think": False,
            "options": {"num_predict": limit, "temperature": 0.2},
        }
        if tools:
            body["tools"] = offered(tools)
        names, count = names_of(tools), 0
        try:
            async with self._client.stream("POST", f"{self._url}/api/chat", json=body) as answer:
                answer.raise_for_status()
                async for line in answer.aiter_lines():
                    if not line.strip():
                        continue
                    piece = json.loads(line)
                    if piece.get("error"):
                        raise ModelError(f"Ollama: {piece['error']}")
                    message = piece.get("message") or {}
                    if message.get("content"):
                        yield message["content"]
                    for asked in message.get("tool_calls") or []:
                        function = asked.get("function") or {}
                        arguments, unread = read_arguments(function.get("arguments"))
                        name = str(function.get("name") or "")
                        call = Call(id=f"call_{count}", name=names.get(name, name), arguments=arguments)
                        if unread is not None:
                            call["unread"] = unread
                        count += 1
                        yield call
        except httpx.HTTPError as error:
            raise readable(error, "Ollama") from error

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self._embedder:
            return None
        try:
            answer = await self._client.post(f"{self._url}/api/embed", json={"model": self._embedder, "input": texts})
            found: list[list[float]] = answer.raise_for_status().json()["embeddings"]
        except (httpx.HTTPError, KeyError):
            return None
        return found

    async def close(self) -> None:
        await self._client.aclose()
