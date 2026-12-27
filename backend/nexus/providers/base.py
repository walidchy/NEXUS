"""The strategy every provider follows. NEXUS never depends on a particular one."""

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, Literal, NotRequired, TypedDict

import httpx


class ModelError(Exception):
    """The model could not answer. The message is written for the user."""


class TooLong(ModelError):
    """What was sent is more than the model can hold. Less of it may work."""


class Call(TypedDict):
    """One use of a tool that a model asks for. Asking is all a model can do: the runner decides."""

    id: str
    name: str
    arguments: dict[str, Any]
    # What the model wrote, when it was not a JSON object. The call is then answered with an error.
    unread: NotRequired[str]
    # The model ran into the longest thing it may write in one go, in the middle of this call.
    cut: NotRequired[bool]


class Turn(TypedDict):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    # On an assistant turn: the tools it asked for. On a tool turn: the call it answers.
    calls: NotRequired[list[Call]]
    call: NotRequired[Call]


class Offer(TypedDict):
    """A tool as a model is told about it: a name, one sentence and a JSON schema."""

    name: str
    description: str
    parameters: dict[str, Any]


class LanguageModel(ABC):
    label: str
    # Whether requests stay on this computer. The interface always shows it.
    private: bool
    # Tokens it can hold at once. A model on a laptop holds far fewer than a service does.
    context: int = 64_000

    @abstractmethod
    async def ready(self) -> bool: ...

    @abstractmethod
    def converse(self, turns: list[Turn], tools: list[Offer], limit: int = 800) -> AsyncIterator[str | Call]:
        """One turn of a model that may use tools: its words in pieces, and each call once it is whole."""

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return None

    async def close(self) -> None:
        return None


async def refuse_errors(answer: httpx.Response, label: str) -> None:
    """Raise for an answer that is an error. The body of a stream has to be asked for before it can be read."""
    if answer.is_error:
        await answer.aread()
        if answer.status_code in {400, 413} and _TOO_LONG.search(answer.text[:2000]):
            raise TooLong(f"{label} cannot hold a text this long.")
        answer.raise_for_status()


_TOO_LONG = re.compile(
    r"exceed\w*[ _](the )?(available )?context|context[ _](length|size|window)|too (long|many tokens)", re.I
)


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


# -- tools, as the OpenAI chat format writes them -----------------------------------------------


def patience(private: bool) -> float:
    """Seconds without a word before a model is given up on.

    A model on this computer reads its instructions and tools before its first word, and on two cores that
    took 135 seconds, once. A service that is silent for two minutes is not coming back.
    """
    return 600.0 if private else 120.0


def wire_name(name: str) -> str:
    """`files.read` travels as `files_read`: most servers allow letters, digits, `_` and `-` only."""
    return name.replace(".", "_")


def offered(tools: list[Offer]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": wire_name(tool["name"]),
                "description": tool["description"],
                "parameters": tool["parameters"],
            },
        }
        for tool in tools
    ]


def names_of(tools: list[Offer]) -> dict[str, str]:
    """From the name on the wire back to the tool's own."""
    return {wire_name(tool["name"]): tool["name"] for tool in tools}


def read_arguments(written: str | dict[str, Any] | None) -> tuple[dict[str, Any], str | None]:
    """The arguments of a call, and the text itself when it is not a JSON object."""
    if isinstance(written, dict):
        return written, None
    if not written or not written.strip():
        return {}, None
    try:
        found = json.loads(written)
    except ValueError:
        return {}, written
    return (found, None) if isinstance(found, dict) else ({}, written)


def as_messages(turns: list[Turn], spelled: bool = True) -> list[dict[str, Any]]:
    """Turns in the chat format. `spelled` writes arguments as a JSON string, the way OpenAI does."""
    messages: list[dict[str, Any]] = []
    for turn in turns:
        if turn["role"] == "assistant" and turn.get("calls"):
            messages.append(
                {
                    "role": "assistant",
                    "content": turn["content"] or None,
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": wire_name(call["name"]),
                                "arguments": json.dumps(call["arguments"], ensure_ascii=False)
                                if spelled
                                else call["arguments"],
                            },
                        }
                        for call in turn["calls"]
                    ],
                }
            )
        elif turn["role"] == "tool":
            call = turn["call"]
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "name": wire_name(call["name"]),
                    "content": turn["content"],
                }
            )
        else:
            messages.append({"role": turn["role"], "content": turn["content"]})
    return messages
