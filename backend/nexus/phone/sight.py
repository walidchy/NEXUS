"""What a phone is shown: the state of the computer, the running plan and the last answers.

Built for the phone, field by field. Nothing is passed on because it happened to be in an object: a new field
elsewhere in NEXUS does not reach a phone until somebody writes it here. A phone that only watches gets short lines.
One that may give orders reads whole answers, and sees what a step touches: nobody can say yes to what they do not see.
"""

from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nexus.application.monitor import Monitor
from nexus.application.operator import Operator
from nexus.application.runner import Runner
from nexus.application.say import say
from nexus.domain.language import Language
from nexus.domain.language.text import unmarked
from nexus.domain.plan import Plan
from nexus.infrastructure import hardware
from nexus.infrastructure.database.repositories import Conversations
from nexus.phone.parcels import Offer
from nexus.security.redaction import redact
from nexus.voice.assistant import Assistant

_LINES, _STEPS, _PLANS, _CHOICES = 6, 12, 3, 6
# A phone that gives orders reads the answers on its own screen: more lines, and whole ones.
_OWN_LINES, _WHOLE = 14, 4000
_KNOWN = 64


def _short(text: str, most: int) -> str:
    """One line of it, without secrets."""
    text = str(redact(" ".join(unmarked(text).split())))
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def _whole(text: str) -> str:
    """An answer with its lines, without the signs of a formatted text and without secrets."""
    lines = [" ".join(line.split()) for line in unmarked(text).splitlines()]
    kept = [line for at, line in enumerate(lines) if line or (at and lines[at - 1])]
    text = str(redact("\n".join(kept).strip()))
    return text if len(text) <= _WHOLE else text[: _WHOLE - 1].rstrip() + "…"


def _choices(message: dict[str, Any]) -> list[dict[str, str]]:
    """What can be answered with one touch, when the last thing NEXUS said was a question."""
    data, language = message["data"], Language(message["language"])
    if data.get("suggestion") or (data.get("automation") or {}).get("harmless"):
        return [{"label": word, "say": word} for word in (say("phone.yes", language), say("phone.no", language))]
    for item in data.get("unclear") or []:
        # "Which one?": the same words again, with the name of the one that is meant.
        return [
            {"label": _short(option["label"], 60), "say": _short(f"{item['source']} {option['label']}", 300)}
            for option in item.get("options", [])[:_CHOICES]
        ]
    return []


class Sight:
    def __init__(
        self,
        monitor: Monitor,
        runner: Runner,
        operator: Operator,
        assistant: Assistant,
        conversations: Conversations,
        thread: Callable[[str], str | None] = lambda _phone: None,
        offers: Callable[[str], list[Offer]] = lambda _phone: [],
        hears: Callable[[], bool] = lambda: False,
    ) -> None:
        self._monitor, self._runner, self._operator = monitor, runner, operator
        self._assistant, self._conversations, self._thread = assistant, conversations, thread
        self._offers, self._hears = offers, hears
        # A line hardly ever changes once it is written, so it is made ready for a phone once.
        self._ready: OrderedDict[tuple[str, bool, int], str] = OrderedDict()

    def _text(self, message: dict[str, Any], whole: bool) -> str:
        key = (str(message["id"]), whole, hash(message["text"]))
        if key not in self._ready:
            self._ready[key] = _whole(message["text"]) if whole else _short(message["text"], 600)
            while len(self._ready) > _KNOWN:
                self._ready.popitem(last=False)
        return self._ready[key]

    def _said(self, chat: str | None, orders: bool) -> list[dict[str, Any]]:
        if chat is None:
            return []
        most = _OWN_LINES if orders else _LINES
        found = self._conversations.messages(chat, 2 * most)
        # A question about a plan has said what it had to say once the answer stands below it. A plan that needed no
        # question has a line without words, for the window that draws the plan there.
        over = {row["data"].get("after") for row in found}
        found = [row for row in found if row["text"] and row["id"] not in over][-most:]
        if not orders:
            return [{"by": row["role"], "text": self._text(row, False)} for row in found]
        lines = [{"id": row["id"], "by": row["role"], "text": self._text(row, True)} for row in found]
        if found and found[-1]["role"] == "nexus" and (choices := _choices(found[-1])):
            lines[-1]["choices"] = choices
        return lines

    def _writing(self, chat: str | None) -> str:
        """The answer that is being written, up to its last whole word: a secret is known by its end."""
        text = self._operator.writing(chat) if chat else ""
        return _whole(text[: max(text.rfind(" "), text.rfind("\n")) + 1])

    def _plan(self, plan: Plan, orders: bool, phone: str) -> dict[str, Any]:
        shown: dict[str, Any] = {
            "request": _short(plan.request, 200),
            "state": plan.state.value,
            "steps": [{"title": _short(step.title, 120), "state": step.state.value} for step in plan.steps[:_STEPS]],
        }
        if orders:
            shown["id"] = plan.id
            shown["asks"] = [
                {
                    "step": step.id,
                    "title": _short(step.title, 200),
                    "touches": _short(step.scope_label, 200),
                    "why": _short(step.reason, 200),
                    # What else one yes is for, until this task ends: the other files there.
                    "covers": _short(Path(step.within).name, 60) if step.spreads == "files" else "",
                    "seal": step.fingerprint,
                    # Otherwise this one waits for a yes at the computer, and the phone says so.
                    "here": self._runner.from_afar(step, phone),
                }
                for step in plan.waiting[:_STEPS]
            ]
        return shown

    def now(self, phone: str = "", may: frozenset[str] = frozenset()) -> dict[str, Any]:
        """The picture for this phone, by what it may do."""
        vitals, view, orders = self._monitor.latest, self._assistant.view, "order" in may
        latest = self._conversations.last()
        chat = (self._thread(phone) if phone else None) or (latest[0] if latest else None)
        picture: dict[str, Any] = {
            "computer": hardware.name(),
            "orders": orders,
            "voice": view.mode.value,
            "phase": self._operator.lifecycle.phase.value,
            "vitals": {
                "cpu": round(vitals.cpu),
                "memory": round(vitals.memory),
                "disk": round(vitals.disk),
                "battery": None if vitals.battery is None else round(vitals.battery),
                "charging": vitals.charging,
            },
            "plans": [self._plan(plan, orders, phone) for plan in self._runner.active[:_PLANS]],
            "said": self._said(chat, orders),
        }
        if orders:
            picture["may"] = sorted(may - {"see", "order"})
            picture["writing"] = self._writing(chat)
            # Told to switch itself off, it can be told until then that it should not.
            picture["ends"] = self._operator.goes_down
            picture["hears"] = self._hears()
        if "files" in may:
            # Its name and nothing of where it lies.
            offers = self._offers(phone)
            picture["ready"] = [{"id": one.id, "name": one.path.name, "size": one.size} for one in offers]
        return picture
