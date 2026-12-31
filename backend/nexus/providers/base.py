"""The strategy every provider follows. NEXUS never depends on a particular one."""

import json
import re
from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import TYPE_CHECKING, Any, Literal, NotRequired, TypedDict

import httpx

from nexus.security.redaction import redact

if TYPE_CHECKING:
    from nexus.providers.line import Seen

# What kind of thing went wrong. It decides what is said about it, and how long NEXUS waits before it asks again.
Why = Literal["credit", "key", "locked", "busy", "offline", "request", "other"]


class ModelError(Exception):
    """The model could not answer. The message is written for the user."""

    def __init__(self, message: str, why: Why = "other") -> None:
        super().__init__(message)
        self.why: Why = why
        # The seconds to wait before it is asked again, when the service named them.
        self.wait: float | None = None


class TooLong(ModelError):
    """What was sent is more than the model can hold. Less of it may work."""


class Declined(ModelError):
    """The service would not answer this. That is an answer, and nothing to try with another model."""


class Call(TypedDict):
    """One use of a tool that a model asks for. Asking is all a model can do: the runner decides."""

    id: str
    name: str
    arguments: dict[str, Any]
    # What the model wrote, when it was not a JSON object. The call is then answered with an error.
    unread: NotRequired[str]
    # The model ran into the longest thing it may write in one go, in the middle of this call.
    cut: NotRequired[bool]


class Picture(TypedDict):
    """A picture for a model that can see: its kind, like `image/webp`, and itself in base 64."""

    kind: str
    data: str


class Turn(TypedDict):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    # On an assistant turn: the tools it asked for. On a tool turn: the call it answers.
    calls: NotRequired[list[Call]]
    call: NotRequired[Call]
    # On a tool turn: what is shown beside the words. Only a model that `sees` is given it.
    picture: NotRequired[Picture]


class Offer(TypedDict):
    """A tool as a model is told about it: a name, one sentence and a JSON schema."""

    name: str
    description: str
    parameters: dict[str, Any]


class LanguageModel(ABC):
    label: str
    # Its name in a sentence: "Haiku has no credit left".
    called: str = "The language model"
    # Whether requests stay on this computer. The interface always shows it.
    private: bool
    # Whether it needs what was measured on a model of two billion numbers: long instructions, a nudge before each
    # request, a second look at what it answers, and French in place of Darija. A model that needs none of it is only
    # held back by it: it was told to call a tool where somebody had asked for a text.
    needs_help: bool = True
    # Whether it can be shown a picture, and point at something in it.
    sees: bool = False
    # Tokens it can hold at once. A model on a laptop holds far fewer than a service does.
    context: int = 64_000
    # What the way to it was like lately. Nothing, for a model on this computer.
    line: "Seen | None" = None

    @property
    def awake(self) -> bool:
        """Whether it can begin at once. Only a model that NEXUS starts itself is ever asleep."""
        return True

    @abstractmethod
    async def ready(self) -> bool: ...

    @abstractmethod
    def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        """One turn of a model that may use tools: its words in pieces, and each call once it is whole.

        `spoken` says that somebody waits for a voice, so a service that can think longer or shorter thinks shorter.
        `last` says that nothing is left to do but talk: the tools are still told, and none is to be used.
        """

    async def prepare(self, opening: list[Turn], tools: list[Offer]) -> None:
        """Somebody is about to ask something: read what every conversation begins with, so that the request
        waits only for itself. For a service that is the line to it, and nothing is said over it yet."""
        if self.private:
            async for _ in self.converse([*opening, {"role": "user", "content": "."}], tools, 1):
                pass

    async def reach(self) -> bool | None:
        """Whether the service can be reached at this moment. None for a model that needs no line."""
        return None

    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        return None

    async def close(self) -> None:
        return None


class Kept[Value]:
    """What a provider holds on to between two rounds of a task, by a name. The oldest is let go first."""

    def __init__(self, most: int = 400) -> None:
        self._held: OrderedDict[str, Value] = OrderedDict()
        self._most = most

    def __setitem__(self, name: str, value: Value) -> None:
        self._held[name] = value
        self._held.move_to_end(name)
        while len(self._held) > self._most:
            self._held.popitem(last=False)

    def get(self, name: str) -> Value | None:
        return self._held.get(name)


# -- what went wrong ----------------------------------------------------------------------------


async def refuse_errors(answer: httpx.Response, label: str) -> None:
    """Raise for an answer that is an error. The body of a stream has to be asked for before it can be read."""
    if answer.is_error:
        await answer.aread()
        raise refusal(answer, label)


_TOO_LONG = re.compile(
    r"exceed\w*[ _](the )?(available )?context|context[ _](length|size|window)|(?:prompt|input|text) is too long"
    r"|too (long|many (?:input )?tokens)",
    re.I,
)
_NO_CREDIT = re.compile(
    r"credit balance|insufficient[ _](?:quota|credits?|balance|funds)|(?:no|out of|run out of) credits?\b|\bbilling\b"
    r"|(?:usage|spend(?:ing)?)[ _]limit",
    re.I,
)
# "You exceeded your quota, see your billing details. Please retry in 32s" is a minute of waiting, and no empty purse.
_LATER = re.compile(r"\b(?:retry|try again) in \d|per[ _]?(?:second|minute)", re.I)
_THE_KEY = re.compile(r"\bapi[ _-]?key\b", re.I)
_MEANS = {
    401: "did not accept the key",
    402: "asks for payment",
    403: "refused the request",
    404: "does not know this model",
    429: "is limiting requests right now",
}


def refusal(answer: httpx.Response, label: str) -> ModelError:
    """What an answer that is an error means, with the reason the service gave: a number alone helps nobody."""
    code, said = answer.status_code, said_in(answer.text)
    if code in {400, 413} and _TOO_LONG.search(answer.text[:2000]):
        return TooLong(f"{label} cannot hold a text this long.")
    meaning = _MEANS.get(code, f"answered with an error ({code})")
    error = ModelError(f"{label} {meaning}{f': {said}' if said else '.'}", why_of(code, said))
    with suppress(ValueError):
        error.wait = float(answer.headers.get("retry-after", ""))
    return error


def why_of(code: int, said: str) -> Why:
    if code in {400, 402, 403, 429} and _NO_CREDIT.search(said) and not _LATER.search(said):
        return "credit"
    if code in {401, 403} or (code == 400 and _THE_KEY.search(said)):
        return "key"
    if code == 402:
        return "credit"
    if code in {408, 409, 425, 429} or code >= 500:
        return "busy"
    return "request" if code in {400, 413, 422} else "other"


def said_in(body: str) -> str:
    """The sentence of the service inside the body of an error. Each has its own way to wrap it, and none is a page."""
    try:
        found = json.loads(body)
    except ValueError:
        return ""
    said = " ".join(str(redact(_sentence(found))).split())
    return said if len(said) <= 300 else f"{said[:300].rstrip()}…"


def _sentence(found: object) -> str:
    if isinstance(found, dict):
        found = [found[name] for name in ("error", "message", "detail", "msg") if name in found]
    if isinstance(found, list):
        return next((said for part in found if (said := _sentence(part))), "")
    return found if isinstance(found, str) else ""


def readable(error: httpx.HTTPError, label: str) -> ModelError:
    if isinstance(error, httpx.HTTPStatusError):
        return refusal(error.response, label)
    if isinstance(error, httpx.TimeoutException):
        return ModelError(f"{label} took too long to answer.", "offline")
    return ModelError(f"{label} cannot be reached.", "offline")


# -- tools, as the OpenAI chat format writes them -----------------------------------------------


# A model that thinks before it answers counts that in the longest answer it may give. A service is given this much on
# top: it is a ceiling, and costs nothing while it is not used.
THINKS = 4_000


def patience(private: bool) -> float:
    """Seconds without a word before a model is given up on.

    A model on this computer reads its instructions and tools before its first word, and on two cores that
    took 135 seconds, once. A service that is silent for two minutes is not coming back.
    """
    return 600.0 if private else 120.0


def wire_name(name: str) -> str:
    """`files.read` travels as `files_read`: most servers allow letters, digits, `_` and `-` only."""
    return name.replace(".", "_")


_WRITTEN = re.compile(r"\b([a-z]+_[a-z_]+)\s*[({]\s*")
_PAIR = re.compile(
    r"""["']?(\w+)["']?\s*[:=]\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s,(){}"']+)\s*,?\s*""", re.DOTALL
)


def written_out(text: str, tools: list[Offer]) -> tuple[str, Call] | None:
    """A call that a small model wrote down as text instead of making it, and the words before it.

    `shell_run{command: "pip install requests"}` and `files_folder(name: "Work", place: "Desktop")` both came from a
    real one. It counts when the tool was offered and is given all it needs, and it is then a call like any other.
    """
    by_name = {wire_name(tool["name"]): tool for tool in tools}
    text = text.replace('<|"|>', '"')
    for found in _WRITTEN.finditer(text):
        tool = by_name.get(found[1])
        if tool is None:
            continue
        place, arguments = found.end(), dict[str, Any]()
        while pair := _PAIR.match(text, place):
            arguments[pair[1]], place = _value(pair[2]), pair.end()
        known, needed = tool["parameters"].get("properties", {}), tool["parameters"].get("required", [])
        if text[place : place + 1] in {")", "}"} and set(needed) <= set(arguments) <= set(known):
            return text[: found.start()].strip(), Call(id="written", name=tool["name"], arguments=arguments)
    return None


def begins_a_call(text: str, tools: list[Offer]) -> bool:
    """Whether a text that is still being written holds a call, or the beginning of one."""
    names = {wire_name(tool["name"]) for tool in tools}
    return any(found[1] in names for found in _WRITTEN.finditer(text))


def _value(written: str) -> Any:
    if written[0] == "'":
        written = json.dumps(written[1:-1].replace("\\'", "'"))
    try:
        # `False` is how Python writes it, and a real line break may stand between the quotes.
        return json.loads(written if written[0] == '"' else written.casefold(), strict=False)
    except ValueError:
        return written.strip('"')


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
