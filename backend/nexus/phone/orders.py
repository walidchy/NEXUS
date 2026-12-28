"""What a phone that may give orders can do: give one, say yes or no to a step, and stop what is running.

An order from a phone is an order like any other. It is read, planned, judged, carried out, checked and written down
by the same code as one that was typed at the computer, and nothing here is a way around any of it. What a phone may
say yes to is decided where every yes is judged (`Runner.from_afar`).
"""

import asyncio
from collections import OrderedDict
from datetime import timedelta
from pathlib import Path
from typing import Any

from nexus.application.operator import Operator, Reply
from nexus.application.runner import Runner
from nexus.domain.clock import now, stamp
from nexus.infrastructure.database.repositories import Conversations
from nexus.security.audit import AuditTrail
from nexus.security.policy import Approval, Choice
from nexus.security.redaction import redact

# How long a conversation waits for its next sentence. After that an order from a phone begins a new one.
FRESH = timedelta(minutes=30)
_REMEMBERED = 64


class Orders:
    def __init__(self, operator: Operator, runner: Runner, conversations: Conversations, audit: AuditTrail) -> None:
        self._operator, self._runner, self._conversations, self._audit = operator, runner, conversations, audit
        # The conversation each phone wrote in last.
        self._threads: dict[str, str] = {}
        # A phone that lost the answer on its way sends the same order again. It is carried out once.
        self._given: OrderedDict[tuple[str, str], asyncio.Task[Reply]] = OrderedDict()

    def thread(self, phone: str) -> str | None:
        """The conversation this phone is in, while it is fresh."""
        mine = self._threads.get(phone)
        return self._fresh(mine) if mine else None

    def _fresh(self, chat: str | None = None) -> str | None:
        """This conversation, or the latest there is, if something was said in it a moment ago."""
        last = self._conversations.last(chat)
        return last[0] if last and last[1] > stamp(now() - FRESH) else None

    async def give(self, phone: dict[str, Any], order: str, text: str, aloud: bool = False) -> None:
        """One order. `order` is the name the phone gave it, by which a second copy is known. `aloud`: it was spoken."""
        key = (str(phone["id"]), order)
        if key not in self._given:
            self._given[key] = asyncio.create_task(self._submit(phone, text, aloud), name=f"order of {phone['id']}")
            while len(self._given) > _REMEMBERED:
                self._given.popitem(last=False)
        try:
            # The phone may hang up while it waits. The order goes on.
            await asyncio.shield(self._given[key])
        except Exception:
            # Nothing came of it, so the same order may be tried again.
            self._given.pop(key, None)
            raise

    def reply(self, phone: str, order: str) -> Reply | None:
        """What an order of this phone led to, once it was taken."""
        given = self._given.get((phone, order))
        return given.result() if given and given.done() and not given.cancelled() and not given.exception() else None

    async def _submit(self, phone: dict[str, Any], text: str, aloud: bool) -> Reply:
        id, name = str(phone["id"]), str(phone["name"])
        said = {"phone": id, "name": name, "request": str(redact(text))[:200]}
        self._audit.write("phone.order", {**said, "spoken": True} if aloud else said)
        # It goes on where this phone was, or else where the computer was a moment ago: "stop it" is about that.
        chat = self.thread(id) or self._fresh()
        reply = await self._operator.submit(text, chat, "phone", name, phone=id, aloud=aloud)
        self._threads[id] = reply.conversation
        return reply

    def received(self, phone: dict[str, Any], files: list[Path]) -> None:
        """Files came from this phone. They stand in its conversation, so “open it” and “move them” are about them."""
        id = str(phone["id"])
        self._threads[id] = self._operator.received(files, self.thread(id) or self._fresh(), str(phone["name"]))

    def answer(self, phone: dict[str, Any], plan: str, step: str, seal: str, yes: bool) -> None:
        """The answer to a step that waits. `seal` is the mark of exactly what the phone showed.

        Raises `AtTheDesk` for a step that only the computer can allow, and `Mismatch` when it waits no longer."""
        found = self._runner.find(plan)
        asked = next((one for one in found.steps if one.id == step), None) if found else None
        # The phone said what else a yes is for, in the same question.
        yes_to: Choice = "task" if asked and asked.within else "once"
        answer = Approval(
            choice=yes_to if yes else "refuse",
            fingerprint=seal,
            channel="phone",
            phone=str(phone["id"]),
            device=str(phone["name"]),
        )
        self._runner.answer(plan, step, answer)

    async def stop(self, phone: dict[str, Any], plan: str) -> bool:
        """Stop one plan. What it has done stays done."""
        stopped = await self._runner.cancel(plan)
        if stopped:
            self._audit.write("phone.stop", {"phone": phone["id"], "name": phone["name"]}, plan)
        return stopped
