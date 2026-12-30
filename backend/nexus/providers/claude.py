"""Claude, through Anthropic's own Messages API.

Two things are different here from every other provider. Before it answers the model thinks, and what it thought comes
back signed, as part of its turn: it has to be sent again exactly as it came, next to the results of the tools it asked
for, or the service refuses the request. A `Turn` has no place for that, so it is kept here, by the call it came with.
It is never shown, said or written to a log. And what is the same in every request, the tools, the instructions and the
conversation so far, is marked for the cache of the service: it is read again for a tenth of its price.
"""

import hashlib
import json
from collections.abc import AsyncIterator
from typing import Any, NamedTuple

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
    Why,
    names_of,
    read_arguments,
    readable,
    refusal,
    wire_name,
)
from nexus.security.redaction import redact

URL = "https://api.anthropic.com/v1"
VERSION = "2026-10-21"
MODEL = "claude-haiku-5-5"
_CACHE = {"type": "ephemeral"}
# While it thinks the service sends a sign of life every few seconds, so half a minute of silence is an end.
_SILENCE = 30.0
_THOUGHTS = frozenset({"thinking", "redacted_thinking"})
# What an error inside a stream means. It comes after a 200, so there is no other number to go by.
_INSIDE: dict[str, Why] = {
    "billing_error": "credit",
    "authentication_error": "key",
    "permission_error": "key",
    "invalid_request_error": "request",
}


class _Came(NamedTuple):
    """A turn of the model the way it came, and what stood before it. No content: it cannot go back like that."""

    content: list[dict[str, Any]]
    before: str


_GONE = _Came([], "")


class Claude(LanguageModel):
    called = "Claude"
    private = False
    needs_help = False
    sees = True
    # Above 100,000 tokens in one request the small model costs five times as much.
    context = 90_000

    def __init__(self, key: str, name: str = "", client: httpx.AsyncClient | None = None) -> None:
        self._name = name or MODEL
        self.label = in_words(self._name)
        # The address is written here and nowhere else, and a redirect is not followed: the key goes to Anthropic.
        self._headers = {"x-api-key": key, "anthropic-version": VERSION}
        self._client = client or line.client(_SILENCE)
        self._line = line.Line(self._client, URL.removesuffix("/v1"))
        self.line = self._line.seen
        self._came: Kept[_Came] = Kept()
        # Fields that an older model refused. See `converse`.
        self._without: set[str] = set()

    async def ready(self) -> bool:
        return True

    async def models(self) -> list[str]:
        """What this key may use, the newest first."""
        try:
            answer = await self._client.get(f"{URL}/models", params={"limit": 1000}, headers=self._headers, timeout=15)
        except httpx.HTTPError as error:
            raise readable(error, self.called) from error
        if answer.is_error:
            raise self._refusal(answer)
        return [str(model["id"]) for model in answer.json().get("data", [])]

    async def prepare(self, opening: list[Turn], tools: list[Offer]) -> None:
        await self._line.open()

    async def reach(self) -> bool:
        return await self._line.open(anew=True)

    def converse(
        self, turns: list[Turn], tools: list[Offer], limit: int = 800, *, spoken: bool = False, last: bool = False
    ) -> AsyncIterator[str | Call]:
        return line.insisted(lambda: self._converse(turns, tools, limit, spoken, last), self._line.seen.was_lost)

    async def _converse(
        self, turns: list[Turn], tools: list[Offer], limit: int, spoken: bool, last: bool
    ) -> AsyncIterator[str | Call]:
        body, before = self._body(turns, tools, limit, spoken, last)
        blocks: dict[int, dict[str, Any]] = {}
        written: dict[int, str] = {}
        stopped = ""
        while True:
            try:
                asked = self._client.stream("POST", f"{URL}/messages", json=body, headers=self._headers)
                async with line.begun(asked) as answer:
                    self._line.used()
                    if answer.is_error:
                        await answer.aread()
                        if "output_config" in body and answer.status_code == 400 and "effort" in answer.text:
                            # An older model does not know how to think less. It is asked once more, without a word
                            # about it, and is not told again.
                            self._without.add("output_config")
                            del body["output_config"]
                            continue
                        if answer.status_code == 400 and self.sees and _shows(turns) and "image" in answer.text:
                            # A model that takes no picture. It goes on with the words, and is offered no eyes again.
                            self.sees = False
                            body, before = self._body(turns, tools, limit, spoken, last)
                            continue
                        raise self._refusal(answer)
                    async for row in answer.aiter_lines():
                        if not row.startswith("data:"):
                            continue
                        event = json.loads(row[5:])
                        match event["type"]:
                            case "content_block_start":
                                blocks[event["index"]] = {
                                    name: value for name, value in event["content_block"].items() if value is not None
                                }
                            case "content_block_delta":
                                block, delta = blocks[event["index"]], event["delta"]
                                match delta["type"]:
                                    case "text_delta":
                                        block["text"] += delta["text"]
                                        if delta["text"]:
                                            yield delta["text"]
                                    case "input_json_delta":
                                        written[event["index"]] = (
                                            written.get(event["index"], "") + delta["partial_json"]
                                        )
                                    case "thinking_delta":
                                        block["thinking"] += delta["thinking"]
                                    case "signature_delta":
                                        block["signature"] = delta["signature"]
                            case "message_delta":
                                stopped = event["delta"].get("stop_reason") or stopped
                            case "error":
                                raise self._inside(event["error"])
                            case "message_stop":
                                break
                    else:
                        raise ModelError(f"{self.called} stopped in the middle of its answer.", "offline")
                break
            except httpx.HTTPError as error:
                raise readable(error, self.called) from error
            except (ValueError, KeyError) as error:
                raise ModelError(f"{self.called} sent an answer that cannot be read.") from error
        if stopped == "refusal":
            raise Declined(f"{self.called} would not answer this.")
        for call in self._calls(blocks, written, stopped, names_of(tools), before):
            yield call

    async def close(self) -> None:
        await self._client.aclose()

    # -- what comes ---------------------------------------------------------------------------

    def _calls(
        self,
        blocks: dict[int, dict[str, Any]],
        written: dict[int, str],
        stopped: str,
        names: dict[str, str],
        before: str,
    ) -> list[Call]:
        """The tools it asks for. The whole turn is kept beside them, to go back as it came."""
        calls: list[Call] = []
        whole = True
        for place in sorted(blocks):
            block = blocks[place]
            if block["type"] != "tool_use":
                continue
            arguments, unread = read_arguments(written.get(place) or block.get("input"))
            call = Call(id=block["id"], name=names.get(block["name"], block["name"]), arguments=arguments)
            # It ran into the longest answer it may give. What it wrote so far may read like a whole call, and is none.
            if stopped == "max_tokens" and place == max(blocks):
                call["unread"], call["cut"] = written.get(place, ""), True
            elif unread is not None:
                call["unread"] = unread
            whole = whole and "unread" not in call
            block["input"] = call["arguments"] if "unread" not in call else {}
            calls.append(call)
        # A text of nothing but spaces is refused when it goes back.
        content = [blocks[place] for place in sorted(blocks) if blocks[place].get("text", ".").strip()]
        if any(block["type"] in _THOUGHTS for block in content):
            words = "".join(block["text"] for block in content if block["type"] == "text")
            self._came[calls[0]["id"] if calls else _said(words)] = _Came(content if whole else [], before)
        return calls

    # -- what goes ----------------------------------------------------------------------------

    def _body(
        self, turns: list[Turn], tools: list[Offer], limit: int, spoken: bool, last: bool
    ) -> tuple[dict[str, Any], str]:
        """The request, and the mark of everything in it that a thought is bound to."""
        told = "\n\n".join(turn["content"] for turn in turns if turn["role"] == "system" and turn["content"])
        listed = [
            {"name": wire_name(tool["name"]), "description": tool["description"], "input_schema": tool["parameters"]}
            for tool in tools
        ]
        messages, before = self._messages(turns, _mark("", [told, listed]))
        body: dict[str, Any] = {
            "model": self._name,
            "max_tokens": limit + THINKS,
            "stream": True,
            "messages": messages,
            # The end of the conversation so far. The next round of the task begins with all of it.
            "cache_control": _CACHE,
            "output_config": {"effort": "low" if spoken else "medium"},
        }
        if told:
            body["system"] = [{"type": "text", "text": told, "cache_control": _CACHE}]
        if listed:
            body["tools"] = [*listed[:-1], {**listed[-1], "cache_control": _CACHE}]
            if last:
                body["tool_choice"] = {"type": "none"}
        for name in self._without:
            body.pop(name, None)
        return body, before

    def _messages(self, turns: list[Turn], mark: str) -> tuple[list[dict[str, Any]], str]:
        """The conversation, with each turn of the model as it came.

        A thought is bound to all that stood before it. When some of that has changed since, because an old result had
        to give way or a call could not be read, the service would refuse it. The oldest thoughts may be left out,
        and none in between, so everything up to the last one that cannot go back stays here.
        """
        messages: list[dict[str, Any]] = []
        came: dict[int, _Came] = {}
        for turn in turns:
            role = "assistant" if turn["role"] == "assistant" else "user"
            blocks, found = self._blocks(turn)
            if turn["role"] == "system" or not blocks:
                continue
            if messages and messages[-1]["role"] == role:
                messages[-1]["content"] += blocks
                if found or len(messages) - 1 in came:
                    came[len(messages) - 1] = _GONE  # it is one turn now, and it did not come as one
                continue
            messages.append({"role": role, "content": blocks})
            if found:
                came[len(messages) - 1] = found
        if messages and messages[0]["role"] == "assistant":
            messages.insert(0, {"role": "user", "content": [{"type": "text", "text": "Go on."}]})
            came = {place + 1: found for place, found in came.items()}
        gone, marks = -1, []
        for place, message in enumerate(messages):
            marks.append(mark)
            mark = _mark(mark, message)
            if place in came and (came[place].before != marks[place] or not came[place].content):
                gone = place
        for place, found in came.items():
            if place > gone:
                messages[place] = {"role": "assistant", "content": found.content}
        return messages, mark

    def _blocks(self, turn: Turn) -> tuple[list[dict[str, Any]], _Came | None]:
        """One turn without its thoughts, and the turn as it came when it had some."""
        words = [{"type": "text", "text": turn["content"]}] if turn["content"].strip() else []
        if turn["role"] == "tool":
            said: str | list[dict[str, Any]] = turn["content"] or "Done."
            if self.sees and (picture := turn.get("picture")):
                # The words come first: read before the picture, they make what is pointed at in it surer.
                source = {"type": "base64", "media_type": picture["kind"], "data": picture["data"]}
                said = [{"type": "text", "text": said}, {"type": "image", "source": source}]
            return [{"type": "tool_result", "tool_use_id": turn["call"]["id"], "content": said}], None
        if turn["role"] != "assistant":
            return words, None
        calls = turn.get("calls") or []
        came = self._came.get(calls[0]["id"] if calls else _said(turn["content"]))
        if came and came.content:
            asked = [block["input"] for block in came.content if block["type"] == "tool_use"]
            if asked != [call["arguments"] for call in calls]:
                came = _GONE  # an old call that had to give way
            else:
                return [block for block in came.content if block["type"] not in _THOUGHTS], came
        return [
            *words,
            *(
                {"type": "tool_use", "id": call["id"], "name": wire_name(call["name"]), "input": call["arguments"]}
                for call in calls
            ),
        ], came

    # -- what goes wrong ----------------------------------------------------------------------

    def _refusal(self, answer: httpx.Response) -> ModelError:
        error = refusal(answer, self.called)
        if answer.status_code == 429 and "retry-after" not in answer.headers:
            # Too many requests come with the seconds to wait. The end of the month's credit does not.
            error.why = "credit"
        return error

    def _inside(self, error: dict[str, Any]) -> ModelError:
        said = str(redact(str(error.get("message") or error.get("type") or "an error")))
        return ModelError(f"{self.called}: {said}", _INSIDE.get(str(error.get("type")), "busy"))


def in_words(name: str) -> str:
    """`claude-haiku-5-5` is Claude Haiku 5.5."""
    words = [part for part in name.split("-") if not (part.isdigit() and len(part) == 8)]
    numbers = [part for part in words if part.isdigit()]
    return " ".join([*(part.capitalize() for part in words if not part.isdigit()), ".".join(numbers)]).strip()


def _shows(turns: list[Turn]) -> bool:
    return any("picture" in turn for turn in turns)


def _said(words: str) -> str:
    """A turn without a call has no name of its own, so its words are its name."""
    return f"said {_mark('', words.strip())}"


def _mark(before: str, value: object) -> str:
    written = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{before}\n{written}".encode()).hexdigest()
