"""Remembering, reminding and answering from files."""

import contextlib
from datetime import datetime, time, timedelta
from typing import Any

from pydantic import Field

from nexus.application.day import NotConnected
from nexus.application.say import delay, moments, say
from nexus.domain.clock import now
from nexus.domain.language.moment import moment_of
from nexus.domain.language.text import fold
from nexus.domain.language.today import named_day
from nexus.domain.language.types import Language
from nexus.domain.plan import Evidence, Risk
from nexus.infrastructure.vision import VisionError
from nexus.security.policy import Scope
from nexus.security.redaction import holds_secret
from nexus.tools.base import Fact, Outcome, Params, Tool, Toolbox, ToolError
from nexus.tools.day import missing, planned_as

# How long before something planned a reminder comes, when nobody said.
_AHEAD = 30
# How many days ahead a reminder may be. The day is one that somebody named, and next year has it again.
_A_YEAR = 366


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
    message: str = Field(min_length=1, max_length=500)
    # From now. Or else a day the way the calendar takes it, and an hour like 15:00.
    minutes: float = 0
    day: str = Field(default="", max_length=40)
    at: str = Field(default="", pattern=r"^$|^([01]?\d|2[0-3]):[0-5]\d$")
    # Something in the calendar, by its name: so many minutes before that.
    before: str = Field(default="", max_length=120)

    def due(self) -> datetime:
        """When it is due. An hour that has passed today is the one of tomorrow, unless today was asked for."""
        moment = now()
        if self.minutes or not (self.day or self.at):
            if self.minutes <= 0:
                raise ToolError("Say when: the `minutes` from now, or a `day` and a time in `at`.")
            return moment + timedelta(minutes=self.minutes)
        local = moment.astimezone()
        named = named_day(self.day, local.date())
        if named is None or named[0] != named[1]:
            raise ToolError(f"“{self.day}” is no single day. Give tomorrow, a weekday or a date like {local.date()}.")
        hour, minute = map(int, (self.at or "9:00").split(":"))
        due = datetime.combine(named[0], time(hour, minute)).astimezone()
        if due <= moment and not self.day:
            due = datetime.combine(named[0] + timedelta(days=1), time(hour, minute)).astimezone()
        if due <= moment:
            raise ToolError(f"{due:%H:%M} on that day has passed.")
        return due


class RemindSet(Tool[RemindParams]):
    name = "reminder.set"
    risk = Risk.READ_ONLY
    summary = (
        "Remind the user of the `message` later: so many `minutes` from now, or on a `day` (today, tomorrow, a weekday or a "
        "date like 2026-12-31) and `at` a time like 15:00, or so many `minutes` `before` something in their calendar, by "
        "its name."
    )
    params = RemindParams
    offered = True
    lasting = True
    says_itself = True

    def title(self, params: RemindParams, box: Toolbox, language: Language) -> str:
        if params.before:
            return say("reminder.before", language, thing=params.before)
        if params.minutes > 0:
            return say(self.name, language, delay=delay(params.minutes, language))
        with contextlib.suppress(ToolError):
            return say("reminder.at", language, when=moments(params.due())[language.value])
        return say("reminder.some_time", language)

    def scope(self, params: RemindParams, box: Toolbox) -> Scope:
        return Scope(key="reminders", label=params.message)

    async def run(self, params: RemindParams, box: Toolbox) -> Outcome:
        if params.before:
            try:
                event = await planned_as(params.before, params.day, box)
            except NotConnected as what_is_missing:
                return missing(what_is_missing)
            if event is None:
                told = f"Nothing called “{params.before}” is in the calendar. Ask the user when it is."
                return Outcome(
                    summary=told, facts=[Fact(key="fact.reminder.no_event", values={"thing": params.before})]
                )
            due = event.begins - timedelta(minutes=params.minutes or _AHEAD)
            if due <= now():
                raise ToolError(f"“{event.title}” begins at {event.begins:%H:%M}, so that moment has passed.")
        else:
            event, due = None, params.due()
        if due - now() > timedelta(days=_A_YEAR):
            raise ToolError("A reminder can be set up to a year ahead.")
        saved = box.reminders.add(params.message, due)
        fact = Fact(key="fact.reminder", values={"when": moments(due), "time": f"{due.astimezone():%H:%M}"})
        if event:
            fact = Fact(key="fact.reminder_before", values={**fact.values, "title": event.title})
        elif due.astimezone().date() != now().astimezone().date():
            fact = Fact(key="fact.reminder_on", values=fact.values)
        return Outcome(
            summary=f"Due {due.astimezone():%d %b, %H:%M}",
            facts=[fact],
            data={"reminder": saved},
            undo={"id": saved["id"]},
        )

    async def undo(self, saved: dict[str, str], box: Toolbox) -> Outcome:
        box.reminders.remove(saved["id"])
        return Outcome(summary="Reminder removed")


class RemindList(Tool[Params]):
    name = "reminder.list"
    risk = Risk.READ_ONLY
    summary = "The reminders that are still to come."
    params = Params

    def title(self, params: Params, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: Params, box: Toolbox) -> Scope:
        return Scope(key="reminders", label="Your reminders")

    async def run(self, params: Params, box: Toolbox) -> Outcome:
        waiting = box.reminders.upcoming()
        fact = Fact(key="fact.reminders", values={"list": _listed(waiting)}) if waiting else _NO_REMINDER
        return Outcome(summary=f"{len(waiting)} reminders", facts=[fact])


class WhichParams(Params):
    # “all”, an hour, or words of what it is about. Empty is the one that was set last.
    which: str = Field(default="", max_length=200)


class RemindRemove(Tool[WhichParams]):
    name = "reminder.remove"
    risk = Risk.READ_ONLY
    summary = "Take back a reminder that is still to come."
    params = WhichParams
    lasting = True

    def title(self, params: WhichParams, box: Toolbox, language: Language) -> str:
        return say(self.name, language)

    def scope(self, params: WhichParams, box: Toolbox) -> Scope:
        return Scope(key="reminders", label=params.which or "Your reminders")

    async def run(self, params: WhichParams, box: Toolbox) -> Outcome:
        waiting = box.reminders.upcoming()
        if not waiting:
            return Outcome(summary="No reminder", facts=[_NO_REMINDER])
        meant = _meant(params.which, waiting)
        if not meant:
            fact = Fact(key="fact.reminder.which", values={"list": _listed(waiting)})
            return Outcome(summary="Which one?", facts=[fact])
        for row in meant:
            box.reminders.remove(row["id"])
        key = "fact.reminder.removed" if len(meant) == 1 else "fact.reminder.removed_all"
        return Outcome(
            summary=f"{len(meant)} removed",
            facts=[Fact(key=key, values={"text": meant[0]["title"].rstrip("."), "count": len(meant)})],
            undo={"kept": [[row["title"], row["due_at"]] for row in meant]},
        )

    async def undo(self, saved: dict[str, list[list[str]]], box: Toolbox) -> Outcome:
        for title, due in saved["kept"]:
            box.reminders.add(title, datetime.fromisoformat(due))
        return Outcome(summary="Reminder set again")


_NO_REMINDER = Fact(key="fact.reminders.none")
# How many are said in a row, and how long the one that was just set is still “the reminder”.
_IN_A_ROW, _JUST_NOW = 5, timedelta(minutes=3)


def _listed(waiting: list[dict[str, Any]]) -> dict[str, str]:
    said = [(row["title"].rstrip("."), moments(datetime.fromisoformat(row["due_at"]))) for row in waiting[:_IN_A_ROW]]
    more = len(waiting) - len(said)
    ends = {"en": f"; and {more} more", "fr": f" ; et {more} de plus", "ary": f"; w {more} khrin"} if more else {}
    return {
        language: "; ".join(f"“{title}” {when[language]}" for title, when in said) + ends.get(language, "")
        for language in ("en", "fr", "ary")
    }


def _meant(which: str, waiting: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those that are meant, or none when nobody can tell."""
    if which == "all":
        return waiting
    if not which.strip():
        just = [row for row in waiting if now() - datetime.fromisoformat(row["created_at"]) < _JUST_NOW]
        return waiting if len(waiting) == 1 else just if len(just) == 1 else []
    said = [fold(word) for word in which.split()]
    about = [row for row in waiting if all(word in fold(row["title"]) for word in said)]
    if about:
        return about if len(about) == 1 else []
    hour = moment_of(f"at {which}", now().astimezone())
    at = {f"{hour.at:%H:%M}", f"{hour.at + timedelta(hours=12):%H:%M}"} if hour and hour.exact else set()
    due = [row for row in waiting if f"{datetime.fromisoformat(row['due_at']).astimezone():%H:%M}" in at]
    return due if len(due) == 1 else []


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
        from nexus.tools.window import limits

        if params.source != "screen":
            return Scope(key="logs", label="Program output")
        off = None if box.settings.current.vision else "Screen reading is off. Turn it on in Settings"
        return Scope(key="screen", label="Your screen", forbidden=off or limits.of_the_front(box))

    async def run(self, params: ErrorParams, box: Toolbox) -> Outcome:
        from nexus.application.errors import explain, find_error

        if params.source == "logs":
            runs = [run for run in reversed(box.supervisor.runs) if params.project in (None, run.project)]
            text = next((found for run in runs if (found := find_error("\n".join(run.log)))), None)
            where = "the output of your programs"
        else:
            try:
                reading = await box.vision.read()
            except VisionError as error:
                raise ToolError(str(error)) from error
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
