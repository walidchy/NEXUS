"""What a phone that may see is shown: the state of the computer, the running plan and the last answers.

Built for the phone, field by field. Nothing is passed on because it happened to be in an object: a new field
elsewhere in NEXUS does not reach a phone until somebody writes it here.
"""

import socket
from typing import Any

from nexus.application.monitor import Monitor
from nexus.application.operator import Operator
from nexus.application.runner import Runner
from nexus.domain.language.text import unmarked
from nexus.infrastructure.database.repositories import Conversations
from nexus.security.redaction import redact
from nexus.voice.assistant import Assistant

_LINES, _STEPS, _PLANS = 6, 12, 3


def _short(text: str, most: int) -> str:
    text = str(redact(" ".join(unmarked(text).split())))
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


class Sight:
    def __init__(
        self,
        monitor: Monitor,
        runner: Runner,
        operator: Operator,
        assistant: Assistant,
        conversations: Conversations,
    ) -> None:
        self._monitor, self._runner, self._operator = monitor, runner, operator
        self._assistant, self._conversations = assistant, conversations
        self._said: list[dict[str, str]] | None = None

    def forget(self) -> None:
        """Something was said. The last lines are read again the next time somebody looks."""
        self._said = None

    def _lines(self) -> list[dict[str, str]]:
        if self._said is None:
            latest = self._conversations.recent(1)
            found = self._conversations.messages(latest[0]["id"], _LINES) if latest else []
            self._said = [{"by": row["role"], "text": _short(row["text"], 600)} for row in found]
        return self._said

    def now(self) -> dict[str, Any]:
        vitals, view = self._monitor.latest, self._assistant.view
        return {
            "computer": socket.gethostname(),
            "voice": view.mode.value,
            "phase": self._operator.lifecycle.phase.value,
            "vitals": {
                "cpu": round(vitals.cpu),
                "memory": round(vitals.memory),
                "disk": round(vitals.disk),
                "battery": None if vitals.battery is None else round(vitals.battery),
                "charging": vitals.charging,
            },
            "plans": [
                {
                    "request": _short(plan.request, 200),
                    "state": plan.state.value,
                    "steps": [
                        {"title": _short(step.title, 120), "state": step.state.value} for step in plan.steps[:_STEPS]
                    ],
                }
                for plan in self._runner.active[:_PLANS]
            ],
            "said": self._lines(),
        }
