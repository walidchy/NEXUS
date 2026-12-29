"""NEXUS as somebody meets it: a request goes in, and what was done and said comes out."""

import asyncio
from pathlib import Path

from nexus.bootstrap import Nexus
from nexus.domain.plan import Plan
from nexus.security import Approval
from tests.fakes import FakeHands, FakeHost, FakeWeb, ScriptedModel, Use


class Desk:
    """NEXUS with a scripted model, in a pretend user folder."""

    def __init__(self, nexus: Nexus, model: ScriptedModel, host: FakeHost, web: FakeWeb, home: Path) -> None:
        self.nexus, self.model, self.host, self.web, self.home = nexus, model, host, web, home
        assert isinstance(nexus.box.hands, FakeHands)
        self.hands = nexus.box.hands
        self.chat: str | None = None

    def plays(self, *script: "str | list[Use]") -> None:
        self.model.script = list(script)

    async def ask(self, text: str, channel: str = "typed", go_on: bool = False) -> tuple[Plan | None, str]:
        """Say something and wait for its end. Returns the plan, if steps were taken, and the last words."""
        chat = self.chat if go_on else None
        reply = await self.nexus.operator.submit(text, chat, channel)  # type: ignore[arg-type]
        self.chat = reply.conversation
        await self.nexus.operator.wait()
        plan = self.nexus.operator.finished(str(reply.plan["id"])) if reply.plan else None
        said = self.nexus.conversations.messages(reply.conversation)[-1]
        return plan, said["text"]

    async def begin(self, text: str, go_on: bool = False) -> str:
        reply = await self.nexus.operator.submit(text, self.chat if go_on else None)
        self.chat = reply.conversation
        assert reply.plan is not None
        return str(reply.plan["id"])

    async def until_asked(self, plan: str) -> None:
        for _ in range(400):
            found = self.nexus.runner.find(plan)
            if found and found.waiting:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("no step waited for an answer")

    def answer(self, plan: str, choice: str = "once") -> None:
        found = self.nexus.runner.find(plan)
        assert found is not None
        step = found.waiting[0]
        self.nexus.runner.answer(plan, step.id, Approval(choice=choice, fingerprint=step.fingerprint))  # type: ignore[arg-type]


def states(plan: Plan | None) -> list[tuple[str, str]]:
    return [(step.tool, step.state.value) for step in plan.steps] if plan else []
