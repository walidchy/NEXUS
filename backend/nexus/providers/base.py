"""The strategy every provider follows. NEXUS never depends on a particular one."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, Literal, TypedDict

import httpx


class ModelError(Exception):
    """The model could not answer. The message is written for the user."""


class Turn(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class LanguageModel(ABC):
    label: str
    # Whether requests stay on this computer. The interface always shows it.
    private: bool

    @abstractmethod
    async def ready(self) -> bool: ...

    @abstractmethod
    def stream(self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600) -> AsyncIterator[str]:
        """The answer in pieces. With a schema, the whole answer is one JSON object."""

    async def complete(self, turns: list[Turn], schema: dict[str, Any] | None = None, limit: int = 600) -> str:
        return "".join([piece async for piece in self.stream(turns, schema, limit)])

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return None

    async def close(self) -> None:
        return None


def readable(error: httpx.HTTPError, label: str) -> ModelError:
    if isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        meaning = {
            401: "did not accept the key",
            402: "asks for payment",
            403: "refused the request",
            404: "does not know this model",
            429: "is limiting requests right now",
        }.get(code, f"answered with an error ({code})")
        return ModelError(f"{label} {meaning}.")
    if isinstance(error, httpx.TimeoutException):
        return ModelError(f"{label} took too long to answer.")
    return ModelError(f"{label} cannot be reached.")
