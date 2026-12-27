"""Remembering, reminding and answering from files."""

from datetime import timedelta

from nexus.application.say import delay, say
from nexus.domain.clock import now
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError


class TextParams(Params):
    text: str


class _MemoryTool(Tool[TextParams]):
    params = TextParams

    def title(self, params: TextParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: TextParams, box: Toolbox) -> Scope:
        return Scope(key="memory", label=params.text[:120])


class Remember(_MemoryTool):
    name = "memory.remember"
    # The user asks for this in so many words, it stays on this computer and can be removed.
    risk = Risk.READ_ONLY
    summary = "Keep a fact or a preference for later conversations. Only when the user asks you to remember it."
    offered = True
    lasting = True

    async def run(self, params: TextParams, box: Toolbox) -> Outcome:
        if holds_secret(params.text):
            raise ToolError("This looks like a password or a key. NEXUS does not store those.")
        saved = box.memory.learn(params.text, source="you")
        return Outcome(
            summary=f"Saved as {saved['type']}",
            facts=[Fact(key="fact.remembered")],
            data={"memory": saved},
            undo={"id": saved["id"]},
        )

    async def verify(self, params: TextParams, box: Toolbox, outcome: Outcome) -> list[Evidence]:
        kept = box.memory.get(outcome.data["memory"]["id"]) is not None
        return [Evidence(ok=kept, label="It is in memory")]

    async def undo(self, saved: dict[str, str], box: Toolbox) -> Outcome:
        box.memory.remove(saved["id"])
        return Outcome(summary="Forgotten")


class Forget(_MemoryTool):
    name = "memory.forget"
    risk = Risk.SENSITIVE
    summary = "Remove what NEXUS remembers about something."

    def scope(self, params: TextParams, box: Toolbox) -> Scope:
        found = box.memory.recall(params.text, limit=20, exact=True, touch=False)
        label = "; ".join(row["content"][:80] for row in found) or "Nothing matches"
        return Scope(key=f"memory:{','.join(sorted(row['id'] for row in found))}", label=label)

    async def run(self, params: TextParams, box: Toolbox) -> Outcome:
        found = box.memory.recall(params.text, limit=20, exact=True, touch=False)
        for row in found:
            box.memory.remove(row["id"])
        key = "fact.forgotten.none" if not found else "fact.forgotten.one" if len(found) == 1 else "fact.forgotten.many"
        return Outcome(
            summary=f"Removed {len(found)} memories",
            facts=[Fact(key=key, values={"count": len(found)})],
        )


class RemindParams(Params):
    minutes: float
    message: str


class RemindSet(Tool[RemindParams]):
    name = "reminder.set"
    risk = Risk.READ_ONLY
    summary = "Remind the user later: `minutes` from now, and the `message` to show then."
    params = RemindParams
    offered = True
    lasting = True

    def title(self, params: RemindParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language, delay=delay(params.minutes, language))

    def scope(self, params: RemindParams, box: Toolbox) -> Scope:
        return Scope(key="reminders", label=params.message)

    async def run(self, params: RemindParams, box: Toolbox) -> Outcome:
        if not 0 < params.minutes <= 60 * 24 * 60:
            raise ToolError("A reminder can be set up to 60 days ahead.")
        due = now() + timedelta(minutes=params.minutes)
        saved = box.reminders.add(params.message, due)
        fact = Fact(key="fact.reminder", values={"time": f"{due.astimezone():%H:%M}"})
        return Outcome(
            summary=f"Due {due.astimezone():%d %b, %H:%M}",
            facts=[fact],
            data={"reminder": saved},
            undo={"id": saved["id"]},
        )

    async def undo(self, saved: dict[str, str], box: Toolbox) -> Outcome:
        box.reminders.remove(saved["id"])
        return Outcome(summary="Reminder removed")


class ErrorParams(Params):
    source: str = "screen"
    project: str | None = None


class ExplainError(Tool[ErrorParams]):
    name = "error.explain"
    risk = Risk.READ_ONLY
    summary = "Explain the last error in a project's output or on the screen."
    params = ErrorParams
    limit = 60.0

    def title(self, params: ErrorParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: ErrorParams, box: Toolbox) -> Scope:
        if params.source == "screen" and not box.settings.current.vision:
            return Scope(
                key="screen",
                label="Your screen",
                forbidden="Screen reading is off. Turn it on in Settings",
            )
        return Scope(
            key="screen" if params.source == "screen" else "logs",
            label="Your screen" if params.source == "screen" else "Program output",
        )

    async def run(self, params: ErrorParams, box: Toolbox) -> Outcome:
        from nexus.application.errors import explain, find_error

        if params.source == "logs":
            runs = [run for run in reversed(box.supervisor.runs) if params.project in (None, run.project)]
            text = next((found for run in runs if (found := find_error("\n".join(run.log)))), None)
            where = "the output of your programs"
        else:
            reading = await box.vision.read()
            text, where = find_error(reading.text), reading.window or "your screen"
        if text is None:
            raise ToolError(f"No error message is visible in {where}.")
        meaning = explain(text)
        fact = Fact(key="fact.plain", values={"text": f"{meaning.title}. {meaning.meaning} {meaning.next_step}"})
        return Outcome(
            summary=meaning.title,
            facts=[fact],
            data={"error": text[:1200], "explanation": meaning.model_dump(), "where": where},
        )
