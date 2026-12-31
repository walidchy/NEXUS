"""The assistant itself: one request in, one verified answer out.

A sentence takes one of two roads. What the grammar reads whole and plainly (open this, louder, start
the backend, remind me) is planned at once and needs no model. Everything else goes to the agent, a
language model that uses tools until the task is done, when one is set up. Without a model NEXUS says
what it did not understand instead of guessing.
"""

import asyncio
import logging
import re
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

from pydantic import BaseModel, PrivateAttr

from nexus.application.agent import Agent, Told, quoted
from nexus.application.briefing import Briefing
from nexus.application.bus import Bus
from nexus.application.memory import own_name
from nexus.application.planner import Planner
from nexus.application.projects import discover
from nexus.application.reckoned import reckoned
from nexus.application.runner import Runner, public
from nexus.application.say import closed, join, say
from nexus.application.starters import told
from nexus.application.thread import kept, noted
from nexus.domain.clock import new_id, now, stamp
from nexus.domain.language import Grammar
from nexus.domain.language.closest import closest
from nexus.domain.language.follow import goes_on
from nexus.domain.language.grammar import Catalogue
from nexus.domain.language.heard import as_meant, asks_for_a_name
from nexus.domain.language.instant import ASKED_BACK, PLAIN
from nexus.domain.language.instant import plain as read_whole
from nexus.domain.language.instant import strangers as unread
from nexus.domain.language.known import everyday, program_of
from nexus.domain.language.names import SITE_NAMES, Named, Names, service_names
from nexus.domain.language.request import said_to_an_assistant
from nexus.domain.language.text import asks_back, brief, plain
from nexus.domain.language.things import Context, is_address, is_path
from nexus.domain.language.types import Goal, Kind, Language, Schedule, Target, Unclear, Understanding, Verb
from nexus.domain.lifecycle import RESTING, Lifecycle, Phase
from nexus.domain.plan import FINISHED, SATISFIED, Origin, Plan, PlanState, Risk, Step, StepState
from nexus.domain.workflow import AutomationError, Workflow, drafted
from nexus.infrastructure.database.repositories import Conversations, Plans
from nexus.infrastructure.hands import HandsError
from nexus.providers import Mind
from nexus.providers.base import Turn
from nexus.security.audit import AuditTrail
from nexus.security.policy import Approval, AtTheDesk, Mismatch, NeedsAHand
from nexus.security.redaction import redact
from nexus.tools.base import Toolbox, ToolError
from nexus.voice.commands import command_of

if TYPE_CHECKING:
    from nexus.application.automations import Automations

log = logging.getLogger(__name__)

# Nobody says a longer name in full: “Developer Command Prompt for VS 2022”.
_SAID_IN_FULL = 3
# Answered without a plan, because nothing on the machine changes and nothing is measured.
_TALK = {
    Verb.GREET,
    Verb.HELP,
    Verb.LIST,
    Verb.RECALL,
    Verb.REVIEW,
    Verb.BRIEF,
    Verb.ASK,
    Verb.UNDO,
    Verb.REPEAT,
    Verb.CANCEL,
    Verb.RECKON,
}
# Answered by the operator itself, never planned: talk, plus questions about NEXUS and "go to sleep".
_ASIDE = _TALK | {Verb.ABOUT, Verb.REST}
# Tasks that have ended, kept for whoever asks what became of them. A conversation leaves no stored plan.
_REMEMBERED = 24
# How much of a conversation goes to the model with a request: this many messages, and letters of each. The agent makes
# it shorter for a model that can hold little.
_THREAD = (21, 6000)
# Of how many requests it is kept what a model read for them, and for how many of them it goes on to the next request.
_READ_OF, _READ_BESIDE = 8, 2
# What these leave behind is what the next “it” means.
_MAKES = frozenset({"files.folder", "files.write", "files.note", "files.copy", "files.move"})
_SUGGESTION_SECONDS = 60.0
# Places in the user's files that are shown below an answer.
_QUOTED = 5
# What takes back a shut down that has not come yet, whatever it was said with: “cancel”, “no”, “don't”.
KEEP_ON = "cancel the shut down"
# How long "what is your portfolio?" stays open, so that "walidchyboub.com" alone is the answer.
_QUESTION_SECONDS = 180.0
# A program installed a minute ago is not in the list yet. It is read again before NEXUS says it is missing,
# and not more often than this.
_LOOK_AGAIN_SECONDS = 20.0
# What the rules say when a sentence is about a project they do not know.
_NO_PROJECT = frozenset({"unknown_target", "no_project"})
# Questions that “and tomorrow?”, “read the first one” or “and of 3000?” can go on with.
_OF_THE_DAY = frozenset({Verb.MAIL, Verb.AGENDA, Verb.WEATHER, Verb.RECKON})
_ENDS_ONE = re.compile(r"(?i)^\W*(?:please\s+)?(?:stop\s+\w+ing\b|arr[êe]te\s+(?:de|d')\s*)")
# “Cancel that”, a moment after it was done. “Stop” and “never mind” are no wish to have it back.
_UNDOES = re.compile(r"(?i)^\W*(?:(?:no|non|lla|لا)\W+)*(?:cancel|annule|annuli|elghi|lghi|[إا]لغي|لغي|أنولي|انولي)")
_IT_IS = re.compile(r"(?i)^(?:it is|it's|its|that is|that's|c'est|hiya|hia|huwa|howa|rah|ra)?\s*(\S+?)[.!]?$")


class Reply(BaseModel):
    """What a request led to. The plan, if there is one, goes on in the background."""

    conversation: str
    message: dict[str, Any]
    plan: dict[str, Any] | None = None
    phase: Phase
    # The line in the conversation that holds the request itself. Not told to anybody outside.
    _line: str = PrivateAttr(default="")


# Where a request was written or said.
Channel = Literal["typed", "voice", "phone"]


class _Offered(NamedTuple):
    chat: str
    draft: Workflow
    approved: list[str]
    until: float
    # It only looks, reminds and opens. Anything more is turned on at the computer.
    harmless: bool


class _Later(NamedTuple):
    """Something for once that was just taken on. “No, never mind” is about it."""

    chat: str
    id: str
    until: float


class _Suggested(NamedTuple):
    chat: str
    order: str
    until: float


class Operator:
    def __init__(
        self,
        box: Toolbox,
        planner: Planner,
        runner: Runner,
        mind: Mind,
        briefing: Briefing,
        conversations: Conversations,
        plans: Plans,
        audit: AuditTrail,
        bus: Bus,
        agent: Agent,
    ) -> None:
        self._box, self._planner, self._runner, self._mind, self._briefing = (
            box,
            planner,
            runner,
            mind,
            briefing,
        )
        self._agent = agent
        # Between two tools the model reads and thinks, and the interface shows that.
        self._agent.thinking = lambda: self.enter(Phase.PLANNING)
        self._done: dict[str, Plan] = {}
        # For a spoken task: what can be said of its answer before it is whole. See `telling`.
        self._telling: dict[str, list[str | None]] = {}
        # What a model read for the last requests, by plan. Kept while NEXUS runs, and never written down.
        self._read: dict[str, str] = {}
        # Plans that were begun with the first half of a sentence, and ended when the rest of it came.
        self._taken_back: set[str] = set()
        self._conversations, self._plans, self._audit, self._bus = conversations, plans, audit, bus
        self.lifecycle = Lifecycle()
        self._runner.on_change = self._follow
        self._tasks: set[asyncio.Task[Any]] = set()
        self._latest: Plan | None = None
        # "Did you mean…?" stays open for a moment, so "yes" is enough.
        self._suggested: _Suggested | None = None
        # An order with a schedule waits for a yes as well. Who keeps it works through the operator, and comes after it.
        self._offered: _Offered | None = None
        self._later: _Later | None = None
        self.automations: Automations
        # What each conversation has been about, so "it", "there" and "that project" have a meaning.
        self._context: dict[str, Context] = {}
        # A question about the screen that waits for its switch: the conversation, the question, and until when.
        self._unseen: tuple[str, str, float] | None = None
        # "Open my portfolio", asked before NEXUS knew what it is: the name, the order, and until when.
        self._undefined: dict[str, tuple[str, str, float]] = {}
        self._looked = -_LOOK_AGAIN_SECONDS

    # -- the state everyone sees --------------------------------------------------------------

    def enter(self, phase: Phase, **details: Any) -> None:
        """Move the lifecycle if the change is allowed, and tell the interface."""
        if self.lifecycle.phase is not phase and self.lifecycle.can(phase) and self.lifecycle.to(phase):
            self._bus.publish("phase.changed", {"phase": phase.value, **details})

    def _follow(self, plan: Plan) -> None:
        """The phase comes from the steps of the running plans. There is no animation without a cause."""
        if self.lifecycle.phase in RESTING or self.lifecycle.phase is Phase.LISTENING:
            return
        states = {step.state for active in (self._runner.active or [plan]) for step in active.steps}
        if StepState.WAITING in states and not states & {StepState.RUNNING, StepState.VERIFYING}:
            self.enter(Phase.AWAITING_APPROVAL, plan=plan.id)
        elif StepState.RUNNING in states:
            self.enter(Phase.EXECUTING, plan=plan.id)
        elif StepState.VERIFYING in states:
            self.enter(Phase.VERIFYING, plan=plan.id)

    # -- a request ----------------------------------------------------------------------------

    def reads(self, text: str) -> bool:
        """Whether every part of this sentence is an order the grammar knows."""
        reading = Grammar(self.catalogue()).read(text)
        return bool(reading.goals) and not reading.unclear

    def begun(self, text: str) -> bool:
        """Whether it is an order that lacks what it is about: “create a folder”, “play”. Whoever pauses there goes on."""
        reading = Grammar(self.catalogue()).read(text)
        return not reading.goals and {item.reason for item in reading.unclear} in ({"no_target"}, {"no_song"})

    def names(self) -> tuple[str, ...]:
        """What the programs, the sites and the projects here are called: the words that an order is expected to hold."""
        return tuple(dict.fromkeys(name.label for name in self._named() if len(name.label.split()) <= _SAID_IN_FULL))

    def as_meant(self, text: str) -> str:
        """A spoken sentence with the name in it that was probably said: “close crow” is Chrome, while that is open."""
        return as_meant(text, self._named(), self._on_the_screen, self._box.settings.current.day.place.name)

    def _named(self) -> tuple[Named, ...]:
        catalogue = self.catalogue()
        return (*catalogue.projects, *catalogue.apps, *SITE_NAMES)

    def _on_the_screen(self) -> set[str]:
        """The programs whose windows are open, by the names they have here."""
        try:
            files = {window.app.casefold() for window in self._box.hands.windows()} if self._box.hands.reach else set()
        except HandsError:
            return set()
        return {app.name for app in self._box.applications if app.file.casefold() in files}

    def meant(self, text: str, conversation: str | None = None) -> Literal["an order", "a question", ""]:
        """What a sentence without its name is to NEXUS: an order that the grammar reads, a question or a request that
        only a model can take, or nothing at all. In a `conversation`, “and tomorrow” may go on with what was asked."""
        grammar, by_form = Grammar(self.catalogue()), said_to_an_assistant(text)
        reading = grammar.read(text)
        goals = reading.goals if not reading.unclear else ()
        # “And tomorrow?” by itself has the form of a question, and nothing that says about what.
        if all(goal.verb is Verb.ASK for goal in goals) and self._context.get(conversation or "", Context()).day:
            following = Grammar(self.catalogue(conversation)).read(text)
            if following.goals and all(goal.verb in _OF_THE_DAY for goal in following.goals):
                return "an order"
        if any(goal.verb is not Verb.ASK for goal in goals):
            if all(goal.verb is Verb.WEATHER for goal in goals) and not by_form:
                return ""  # “And now, the weather for tomorrow”: a television says that as well
            if any(goal.verb is Verb.STOP and grammar.things.is_unknown(goal.target) for goal in goals):
                # “Close the door”, « arrête de crier »: nothing on this computer has that name. “Close scroll” is one that
                # was heard wrong, and a model may know which.
                return "a question" if self._mind.model is not None and asks_for_a_name(text) else ""
            if read_whole(grammar, reading) or not unread(grammar, text):
                return "an order"
            # “The battery of my phone is dead” holds an order, and says something else.
            return ("a question" if self._mind.model is not None else "an order") if by_form else ""
        if goals or (self._mind.model is not None and by_form):
            return "a question"
        # “No, the other one” is nothing by itself, and goes on with what was asked or done a moment ago.
        begun = self._mind.model is not None and conversation is not None and conversation in self._context
        return "a question" if begun and goes_on(text) else ""

    def catalogue(self, conversation: str | None = None, away: bool = False) -> Catalogue:
        projects = self._box.projects.all()
        aliases = self._box.memory.aliases()
        apps = self._box.applications
        programs = {app.id: program_of(app.file, app.package, app.name) for app in apps}
        browsers = frozenset(id for id, known in programs.items() if known and known.role == "browser")
        meant = everyday(apps)
        return Catalogue(
            projects=tuple(
                Named.of(
                    Kind.PROJECT,
                    project.id,
                    project.name,
                    [project.id, *aliases.get(project.id, [])],
                )
                for project in projects
            ),
            # A program is found by every name people give it, whatever the system calls it: "Calculatrice"
            # is also "Calculator", "calc" and "l7asiba".
            apps=tuple(
                Named.of(Kind.APP, app.id, app.name, [known.name, *known.also] if (known := meant.get(app.id)) else [])
                for app in apps
            ),
            roles={project.id: frozenset(task.role for task in project.tasks) for project in projects},
            current=self._box.projects.last_used(),
            own=tuple(self._own(self._box.memory.owned())),
            browsers=browsers,
            context=replace(self._context.get(conversation or "", Context()), on_the_phone=away),
        )

    @staticmethod
    def _own(owned: dict[str, str]) -> list[Named]:
        """What the user has explained once: "my portfolio is walidchyboub.com"."""
        named: list[Named] = []
        for name, value in owned.items():
            kind, _, where = value.partition(":")
            if kind == "address" and where:
                label = where.removeprefix("https://").removeprefix("http://").rstrip("/")
                named.append(Named.of(Kind.ADDRESS, where, label, [name]))
            elif kind == "path" and where:
                named.append(Named.of(Kind.PATH, where, name, [name]))
        return named

    def _defines(self, chat: str, text: str) -> str | None:
        """The sentence that explains a name of the user's own, if this is one.

        Either said in full, "my portfolio is walidchyboub.com", or as the answer to the question NEXUS has
        just asked about it: "walidchyboub.com".
        """
        if self._box.memory.own_of(text):
            return text
        asked = self._undefined.get(chat)
        answer = _IT_IS.match(text)
        if (
            asked
            and time.monotonic() < asked[2]
            and answer
            and (is_address(answer.group(1)) or is_path(answer.group(1)))
        ):
            return f"my {asked[0]} is {answer.group(1)}"
        return None

    def _remember_context(self, chat: str, goals: list[Goal], unclear: list[Unclear]) -> None:
        """Keep the things this turn touched, so the next sentence can point back at them."""
        fresh = [goal.target for goal in reversed(goals) if goal.target]
        fresh += [goal.using for goal in reversed(goals) if goal.using]
        fresh += [item.options[0] for item in unclear if item.reason in {"bare", "ambiguous"} and item.options]
        before = self._context.get(chat, Context())
        seen: dict[tuple[str, str], Target] = {}
        for target in [*fresh, *before.recent]:
            seen.setdefault((target.kind.value, target.id), target)
        day = goals[-1] if goals and goals[-1].verb in _OF_THE_DAY else None
        self._context[chat] = Context(
            recent=tuple(seen.values())[:8],
            last=tuple(goals) or before.last,
            # After “any new mail?”, “delete it” is about no file that was opened before.
            by_model=day is not None or (before.by_model and not fresh),
            switched=_switched(goals, before.switched),
            day=day,
        )

    def received(self, files: list[Path], conversation: str | None, device: str) -> str:
        """Files have come from a phone. They are a turn of the conversation, so that the next order is about them."""
        language = self._language(self._latest.language if self._latest else Language.ENGLISH)
        names = ", ".join(file.name for file in files[:8]) + ("…" if len(files) > 8 else "")
        chat = self._conversations.open(conversation, title=names)
        before = self._context.get(chat, Context())
        came = [Target(kind=Kind.PATH, id=str(file), label=file.name) for file in files[:4]]
        self._context[chat] = Context(recent=(*came, *before.recent)[:8], last=before.last)
        self._say("user", chat, names, language, "phone", {**(_from(device) or {}), "files": len(files)})
        key = "phone.file" if len(files) == 1 else "phone.files"
        folder = "/".join(files[0].parent.parts[-2:])
        self._say("nexus", chat, say(key, language, name=names, count=len(files), folder=folder), language)
        return chat

    def expect(self) -> None:
        """NEXUS was called. While the request is still being said, a model on this computer loads, and the project
        that was opened a moment ago becomes “this project”."""
        if (model := self._mind.thinks) and not model.awake:
            self._start(self._agent.warm(), "warm the model")
        self._start(self.look_for_projects(), "look for projects")

    async def submit(
        self,
        text: str,
        conversation: str | None = None,
        channel: Channel = "typed",
        device: str = "",
        instead_of: Reply | None = None,
        phone: str = "",
        aloud: bool = False,
    ) -> Reply:
        """`phone` is the one it came from, `device` its name, and `aloud` says that it was spoken there. `instead_of` is
        what the first half of this sentence led to, when it was taken for all of it: that ends, and its line in the
        conversation gets the whole sentence."""
        text, away = plain(text).strip(), channel == "phone"
        origin = Origin(channel=channel, phone=phone, aloud=aloud or channel == "voice")
        if channel != "voice" and (answered := self._answered(text, conversation, origin, device)):
            return answered
        half = await self._take_back(instead_of) if instead_of else None
        chat = self._conversations.open(conversation, title=text)
        if (
            self.lifecycle.phase not in RESTING
            and self.lifecycle.phase is not Phase.LISTENING
            and not self._runner.active
        ):
            self.lifecycle = Lifecycle()
        self.enter(Phase.UNDERSTANDING)
        grammar = Grammar(self.catalogue(chat, away))
        suggested, self._suggested = self._suggested, None
        meant = suggested is not None and conversation in {None, suggested.chat} and time.monotonic() < suggested.until
        if suggested and meant and command_of(text) == "yes":
            text = suggested.order
        reading = grammar.read(text)
        if instead := self._behind(chat, reading, away):
            text, reading = instead, grammar.read(instead)
        language, line = self._language(reading.language), str(redact(text))
        said = self._conversations.rewrite(half, line, language.value) if half else None
        if said:
            self._bus.publish("message.added", said)
        else:
            said = self._say("user", chat, line, language, channel, _from(device))
        reply = await self._answer_to(said, text, grammar, reading, language, origin)
        reply._line = said["id"]
        return reply

    async def _answer_to(
        self,
        said: dict[str, Any],
        text: str,
        grammar: Grammar,
        reading: Understanding,
        language: Language,
        origin: Origin,
    ) -> Reply:
        """`said` is the line in the conversation that holds the request."""
        chat, spoken, away = str(said["conversation"]), origin.aloud, origin.channel == "phone"
        offered, self._offered = self._offered, None
        if offered and offered.chat == chat and time.monotonic() < offered.until:
            word = command_of(text)
            if word == "yes" and away and not offered.harmless:
                self._offered = offered
                return self._answer(chat, say("phone.automation", language), language)
            if word == "yes":
                return self._keep_automation(offered, language)
            if word == "no":
                return self._answer(chat, say("automation.no", language), language)
        goals, unclear = list(reading.goals), list(reading.unclear)

        if reading.trigger and _ends_one(reading):
            reply, data = await self._about("automations", language)
            return self._answer(chat, reply, language, data)
        if reading.trigger:
            return await self._offer_automation(chat, reading, language, away)
        kept, self._later = self._later, None
        if kept and kept.chat == chat and time.monotonic() < kept.until and _takes_back(text, goals):
            self.automations.remove(kept.id)
            return self._answer(chat, say("automation.no", language), language)
        reasons = {item.reason for item in unclear}
        if ("missing" in reasons and await self._look_again()) or (
            reasons & _NO_PROJECT and await self.look_for_projects()
        ):
            # It came to this computer since the list was read, or NEXUS has only just started.
            reading = Grammar(self.catalogue(chat, away)).read(text)
            goals, unclear = list(reading.goals), list(reading.unclear)
        if (definition := self._defines(chat, text)) and all(item.reason == "no_action" for item in unclear):
            # It is remembered through the same step as "remember that…", and what was asked before is done now.
            goals, unclear = self._taught(chat, definition, goals), []
        self._remember_context(chat, goals, unclear)
        if [goal.verb for goal in goals] == [Verb.ALLOW]:
            return self._answer(chat, say("phone.screen" if away else "screen.on", language), language)
        if self._needs_to_see(goals):
            if away:
                return self._answer(chat, say("phone.screen", language), language, well=False)
            return self._offer_the_screen(chat, text, language)
        if self._mind.model is not None and not self._for_grammar(grammar, reading, goals, unclear):
            return await self._work(chat, text, language, origin, said)
        if await self._has_to_be_looked_for(goals):
            return await self._work(chat, text, language, origin, said)
        aside = [goal for goal in goals if goal.verb in _ASIDE]
        if aside and len(goals) == len(aside) and not unclear:
            return await self._aside(chat, aside, text, language, origin)
        if not goals:
            return await self._cannot(chat, text, unclear, language, spoken)
        return await self._plan(
            chat,
            text,
            language,
            [goal for goal in goals if goal.verb not in _ASIDE] or goals,
            unclear,
            origin,
        )

    def _answered(self, text: str, conversation: str | None, origin: Origin, device: str) -> Reply | None:
        """A yes or a no that was typed while a step of this conversation waits for one."""
        word = command_of(text)
        if word not in {"yes", "no"}:
            return None
        waiting = [plan for plan in self._runner.active if plan.waiting and conversation in {None, plan.conversation}]
        if len(waiting) != 1:
            return None
        plan, missing = waiting[0], ""
        said = self._say("user", plan.conversation, text, plan.language, origin.channel, _from(device))
        for step in plan.waiting:
            approval = Approval(
                choice="once" if word == "yes" else "refuse",
                fingerprint=step.fingerprint,
                channel="phone" if origin.channel == "phone" else "screen",
                phone=origin.phone,
                device=device,
                aloud=origin.aloud,
            )
            try:
                self._runner.answer(plan.id, step.id, approval)
            except AtTheDesk:
                missing = "phone.at_desk"
            except NeedsAHand:
                missing = "phone.touch"
            except Mismatch:
                log.info("The step was answered on the screen at the same moment")
        if missing:
            # The question is still open. All there is to tell is why this yes did not count.
            said = self._say("nexus", plan.conversation, say(missing, plan.language), plan.language)
            return Reply(conversation=plan.conversation, message=said, phase=self.lifecycle.phase)
        return Reply(conversation=plan.conversation, message=said, plan=public(plan), phase=self.lifecycle.phase)

    async def _aside(self, chat: str, goals: list[Goal], text: str, language: Language, origin: Origin) -> Reply:
        """What is answered without a plan: a question about NEXUS, "go to sleep", or ordinary talk."""
        goal = goals[0]
        if goal.verb is Verb.ABOUT:
            reply, data = await self._about(goal.text or "model", language)
            return self._answer(chat, reply, language, data)
        if goal.verb is Verb.REST:
            self._bus.publish("nexus.rest", {"away": False})
            return self._answer(chat, say("rest", language), language)
        return await self._talk(chat, goals, text, language, origin)

    async def _about(self, topic: str, language: Language) -> tuple[str, dict[str, Any]]:
        """The truth about NEXUS itself, read from its real state — never from a model's idea of it."""
        status = await self._mind.status()
        voice = self._box.settings.current.voice
        if topic == "model":
            installed = self._mind.installed()
            if (thinks := self._mind.thinks) and status["ready"]:
                key = "about.model_on" if thinks.private else "about.model_online"
                return say(key, language, name=thinks.label), {"mind": status}
            if installed:
                return say("about.model_off", language, name=installed[0]), {"mind": status, "packs": installed}
            return say("about.model_none", language), {"mind": status}
        if topic == "microphone":
            return say("about.mic_on" if voice.microphone else "about.mic_off", language), {}
        if topic == "version":
            from nexus import __version__

            return say("about.version", language, version=__version__), {}
        if topic == "doing":
            return self.doing(language), {}
        if topic == "automations":
            on = [f"{row['name']} ({', '.join(row['when'])})" for row in self.automations.all() if row["enabled"]]
            if not on:
                return say("about.no_automations", language), {}
            return say("about.automations", language, names="; ".join(on[:6])), {}
        if topic == "privacy" and self._mind.model and not self._mind.model.private:
            return say("about.privacy_online", language, name=self._mind.model.called), {}
        return say(f"about.{topic}", language), {}

    def doing(self, language: Language) -> str:
        """What NEXUS is busy with at this moment: the plan that runs, and the step it has reached."""
        plans = self._runner.active
        if not plans:
            return say("doing.nothing", language)
        plan = plans[-1]
        if plan.waiting:
            return say("doing.waiting", language, request=plan.request, step=plan.waiting[0].title)
        done = sum(step.state in FINISHED for step in plan.steps)
        current = next((step for step in plan.steps if step.state in {StepState.RUNNING, StepState.VERIFYING}), None)
        if current is None:
            return say("doing.plan", language, request=plan.request)
        return say("doing.step", language, request=plan.request, step=current.title, at=done + 1, total=len(plan.steps))

    async def halt(self) -> tuple[int, int]:
        """The emergency stop: no plan goes on, and every program NEXUS started ends. Plans, then programs."""
        plans = await self._runner.stop_everything()
        runs = await self._box.supervisor.stop_all()
        return plans, len(runs)

    def _language(self, heard: Language) -> Language:
        chosen = self._box.settings.current.interface.reply_in
        return heard if chosen == "auto" else Language(chosen)

    # -- what a few words stand for -----------------------------------------------------------

    def _behind(self, chat: str, reading: Understanding, away: bool) -> str | None:
        """What is meant by a sentence that answers what NEXUS has just said, spelled out as an order."""
        said = [goal.verb for goal in reading.goals]
        if said == [Verb.ALLOW]:
            # The question that waited for the switch is answered now. No phone turns this switch.
            return None if away else self._see_from_here(chat)
        return KEEP_ON if (reading.refused or said == [Verb.CANCEL]) and self.goes_down else None

    def _needs_to_see(self, goals: list[Goal]) -> bool:
        """Whether this is about what is on the screen, and reading it is turned off."""
        return not self._box.settings.current.vision and any(
            goal.verb is Verb.LOOK or (goal.verb is Verb.EXPLAIN and goal.text == "screen") for goal in goals
        )

    async def _has_to_be_looked_for(self, goals: list[Goal]) -> bool:
        """Whether something in the window in front is meant that it does not call by the name that was said. A model that
        works in windows finds out which that is."""
        model = self._mind.thinks
        if model is None or model.needs_help or not self._box.settings.current.desktop_control:
            return False
        return await asyncio.to_thread(self._planner.has_to_be_looked_for, goals)

    def _offer_the_screen(self, chat: str, text: str, language: Language) -> Reply:
        """Say what is missing, and offer it where it is missing: a button, or a yes that is said."""
        order, until = say("screen.turn_on", language), time.monotonic() + _SUGGESTION_SECONDS
        self._suggested, self._unseen = _Suggested(chat, order, until), (chat, text, until)
        told = [say("screen.off", language)]
        if (model := self._mind.thinks) and not model.private:
            settings = self._box.settings.current
            seen = model.sees and settings.trust == "full" and settings.desktop_control and self._box.hands.reach
            told.append(say("screen.shown" if seen else "screen.goes", language, name=model.called))
        return self._answer(chat, join(told), language, {"suggestion": order})

    def _see_from_here(self, chat: str) -> str | None:
        """Turn on the reading of the screen, as the user has just said. Returns the question that waited for it."""
        if not self._box.settings.current.vision:
            changed = self._box.settings.update({"vision": True})
            self._audit.write("settings.vision", {"enabled": True})
            self._bus.publish("settings.changed", changed)
        asked, self._unseen = self._unseen, None
        return asked[1] if asked and asked[0] == chat and time.monotonic() < asked[2] else None

    @property
    def goes_down(self) -> str:
        """The moment at which the computer shuts down or restarts, if it was told to and that has not come yet."""
        told = (
            step.data["goes_down_at"]
            for plan in self._plans.recent(10)
            for step in reversed(plan.steps)
            if step.state in SATISFIED and "goes_down_at" in step.data
        )
        moment: str = next(told, "")
        return moment if moment > stamp() else ""

    # -- who takes a sentence -----------------------------------------------------------------

    @staticmethod
    def _for_grammar(grammar: Grammar, reading: Understanding, goals: list[Goal], unclear: list[Unclear]) -> bool:
        """Whether the grammar keeps this sentence although a model is there to think about it."""
        context = grammar.catalogue.context
        if unclear and all(item.reason in ASKED_BACK for item in unclear):
            # "Which one?": the grammar asks back about what it half understood, and does the rest. Not when the
            # rest is a task ("write a script that says hi, and run it"), and not right after the model has done
            # one: "run it" is then about what it made.
            return not context.by_model and all(goal.verb in PLAIN for goal in goals)
        if context.by_model:
            # “Open it”, after a model has found something, is about that. The rules would open what they knew last.
            alone = replace(grammar.catalogue, context=replace(context, recent=(), last=()))
            if Grammar(alone).read(reading.text).goals != reading.goals:
                return False
        return read_whole(grammar, reading.model_copy(update={"goals": tuple(goals), "unclear": tuple(unclear)}))

    # -- a task for the model -----------------------------------------------------------------

    def untouched(self, id: str) -> bool:
        """Whether this plan has changed nothing so far: it still thinks, or it only looked."""
        plan = self._runner.find(id) or self._plans.get(id)
        waits = {StepState.PENDING, StepState.WAITING}
        return plan is None or all(step.risk is Risk.READ_ONLY or step.state in waits for step in plan.steps)

    async def _take_back(self, reply: Reply) -> str | None:
        """End what the first half of a sentence led to. Returns its line in the conversation. When something was
        changed for it, it was an order of its own, and stays."""
        id = str(reply.plan["id"]) if reply.plan else ""
        if id and not self.untouched(id):
            return None
        if self._runner.find(id):
            self._taken_back.add(id)
            await self._runner.cancel(id)
            for _ in range(100):  # it lets go of the model first, which takes a moment
                if self._runner.find(id) is None:
                    break
                await asyncio.sleep(0.01)
        return reply._line

    def _was_half(self, plan: Plan) -> bool:
        """The sentence behind this plan went on, and another one answers all of it. Nothing is said about this half."""
        if plan.id not in self._taken_back:
            return False
        self._taken_back.discard(plan.id)
        self._telling.pop(plan.id, None)
        return True

    async def _work(self, chat: str, text: str, language: Language, origin: Origin, said: dict[str, Any]) -> Reply:
        """Hand the request to the agent. It goes on in the background, and its answer comes when it is done."""
        self.enter(Phase.PLANNING)
        plan = Plan(
            id=new_id("plan"),
            conversation=chat,
            request=text,
            language=language,
            origin=origin.model_copy(update={"by": "model"}),
            created_at=stamp(),
        )
        self._audit.write(
            "plan.created", {"request": text, "steps": [], "read_by": "model", "channel": origin.channel}, plan.id
        )
        self._latest = plan
        self._context[chat] = replace(self._context.get(chat, Context()), by_model=True)
        self._start(self._think(plan, origin.aloud), f"task {plan.id}")
        await asyncio.sleep(0)  # the task is registered before anyone can ask about it
        return Reply(conversation=chat, message=said, plan=public(plan), phase=self.lifecycle.phase)

    async def _think(self, plan: Plan, spoken: bool) -> None:
        told = Told()
        ahead = self._telling[plan.id] = []
        async with self._runner.working(plan):
            history = self._history(plan.conversation, plan.request)
            told = await self._agent.work(plan, history, spoken, ahead.append)
        if self._was_half(plan):
            return
        if read := kept(plan, self._planner.brings, quoted):
            self._read[plan.id] = read
            while len(self._read) > _READ_OF:
                self._read.pop(next(iter(self._read)))
        well = not (told.problem or told.unfinished or told.stopped) and plan.state is not PlanState.CANCELLED
        plan.reply = self._agent.reply(plan, told, spoken)
        context = self._context.get(plan.conversation, Context())
        done = [step for step in plan.steps if step.state in SATISFIED]
        if done:
            last = done[-1]
            context = replace(
                context, switched=str(last.params.get("action", "")) if last.tool == "computer.do" else ""
            )
        self._context[plan.conversation] = replace(context, asked=asks_back(plan.reply))
        self._runner.close(plan, PlanState.COMPLETED if well else PlanState.FAILED)
        self._done[plan.id] = plan
        while len(self._done) > _REMEMBERED:
            self._telling.pop(gone := next(iter(self._done)), None)
            self._done.pop(gone)
        numbers = {
            "rounds": told.rounds,
            "tools": told.calls,
            "first_ms": round(told.first_ms) if told.first_ms is not None else None,
            "took_ms": round(told.took_ms),
        }
        self._audit.write("task.finished", {"state": plan.state.value, "by": told.by, **numbers}, plan.id)
        data: dict[str, Any] = {"by": told.by, **numbers}
        if told.outside:
            data["outside"] = True
        if told.notice:
            data["notice"] = told.notice
        if told.why and (pack := self._mind.to_get):
            data["offer"] = pack
        if plan.steps:
            data |= {"plan": plan.id, "result": plan.state.value, **_quotes(plan)}
        self._say("nexus", plan.conversation, plan.reply, plan.language, data=data)
        if plan.steps:
            self._bus.publish("plan.finished", public(plan))
        if not self._runner.active:
            if plan.state is PlanState.CANCELLED:
                self.enter(Phase.IDLE)
            else:
                self._settle(well)

    async def _plan(
        self,
        chat: str,
        text: str,
        language: Language,
        goals: list[Goal],
        unclear: list[Unclear],
        origin: Origin,
        approved: frozenset[str] = frozenset(),
    ) -> Reply:
        self.enter(Phase.PLANNING)
        plan = await asyncio.to_thread(self._planner.plan, text, chat, language, goals, unclear, origin, approved)
        if not plan.steps:
            return await self._cannot(chat, text, plan.unclear, language, origin.aloud)
        waiting = any(step.decision == "ask" for step in plan.steps)
        missed = [self.explain(item, language) for item in plan.unclear]
        # That it begins needs no words: the plan is there to be seen. A question does.
        opening = say("needs_you", language) if waiting else ""
        message = self._say(
            "nexus",
            chat,
            join([opening, *missed]),
            language,
            data={
                "plan": plan.id,
                "unclear": [item.model_dump(mode="json") for item in plan.unclear],
            },
        )
        self._audit.write(
            "plan.created",
            {
                "request": text,
                "steps": [step.title for step in plan.steps],
                "read_by": origin.by,
                "channel": origin.channel,
            },
            plan.id,
        )
        self._latest = plan
        self._start(self._carry_out(plan, message["id"]), f"plan {plan.id}")
        await asyncio.sleep(0)  # the plan is registered before anyone can ask about it
        return Reply(conversation=chat, message=message, plan=public(plan), phase=self.lifecycle.phase)

    async def _carry_out(self, plan: Plan, message: str) -> None:
        await self._runner.run(plan)
        if self._was_half(plan):
            return
        plan.reply = self._report(plan)
        self._plans.save(plan)
        self._point_at_what_was_made(plan)
        if any(fact["key"] == "fact.weather.which_city" for step in plan.steps for fact in step.data.get("facts", [])):
            context = self._context.get(plan.conversation, Context())
            self._context[plan.conversation] = replace(context, asked_for_a_city=True)
        # A model that reads this answer later has to know when it repeats an e-mail or an invitation.
        strangers = {"outside": True} if self._planner.quotes_strangers(plan) else {}
        self._say(
            "nexus",
            plan.conversation,
            plan.reply,
            plan.language,
            data={"plan": plan.id, "result": plan.state.value, "after": message, **_quotes(plan), **strangers},
        )
        self._bus.publish("plan.finished", public(plan))
        if not self._runner.active:
            if plan.state is PlanState.CANCELLED:
                self.enter(Phase.IDLE)
            else:
                self._settle(plan.state is PlanState.COMPLETED)

    def _point_at_what_was_made(self, plan: Plan) -> None:
        """“Open it”, after a folder or a file was made, is that one. It was the place it had been put in: the Desktop."""
        made = [
            Path(str(step.data["path"]))
            for step in plan.steps
            if step.state in SATISFIED and step.tool in _MAKES and step.data.get("path")
        ]
        if not made:
            return
        before = self._context.get(plan.conversation, Context())
        came = [Target(kind=Kind.PATH, id=str(path), label=path.name) for path in reversed(made)]
        self._context[plan.conversation] = replace(before, recent=(*came, *before.recent)[:8])

    def _settle(self, well: bool) -> None:
        if self.lifecycle.phase not in RESTING:
            self.enter(Phase.COMPLETED if well else Phase.FAILED)

    def _report(self, plan: Plan) -> str:
        """Only what was verified is claimed."""
        language = plan.language
        facts = [
            say(fact["key"], language, **fact["values"])
            for step in plan.steps
            if step.state in SATISFIED
            for fact in step.data.get("facts", [])
        ]
        finished = [step for step in plan.steps if step.state in SATISFIED]
        problem = next((step for step in plan.steps if step.state is StepState.FAILED), None) or next(
            (step for step in plan.steps if step.state is StepState.REFUSED), None
        )
        if plan.state is PlanState.CANCELLED:
            return say(
                "cancelled",
                language,
                done=say("cancelled_steps", language, count=len(finished)) if finished else "",
            )
        if problem is None:
            if all(step.risk is Risk.READ_ONLY for step in plan.steps) and facts:
                return join(facts)
            if all(step.state is StepState.ALREADY for step in plan.steps) and facts:
                return say("already", language, facts=join(facts))
            return say("done", language, facts=join(facts)) if facts else say("done_plain", language)
        if problem.state is StepState.REFUSED and not finished:
            return (
                say("refused", language)
                if problem.decision != "deny"
                else say("failed", language, problem=closed(problem.reason))
            )
        if not finished:
            return say("failed", language, problem=closed(problem.error or ""))
        return say("partly", language, ok=len(finished), all=len(plan.steps), problem=closed(problem.error or ""))

    # -- talking ------------------------------------------------------------------------------

    async def _talk(self, chat: str, goals: list[Goal], text: str, language: Language, origin: Origin) -> Reply:
        goal = goals[0]
        data: dict[str, Any] = {}
        match goal.verb:
            case Verb.GREET if goal.text == "thanks":
                reply = say("greet.thanks", language)
            case Verb.GREET:
                hour = now().astimezone().hour
                part = "greet.morning" if 5 <= hour < 12 else "greet.evening" if hour >= 18 or hour < 4 else "greet.day"
                name = self._box.settings.current.interface.name
                reply = say(
                    part,
                    language,
                    name=f" {name}" if name else "",
                    fact=say("greet.ready", language),
                )
            case Verb.HELP:
                trust = self._box.settings.current.trust
                more = "help.model" if self._mind.model else "help.no_model"
                reply = join([say(key, language) for key in ("help.orders", more, f"help.{trust}")])
            case Verb.BRIEF:
                facts = data["briefing"] = await self._briefing.collect()
                reply = self._briefing.tell(facts, language)
                if facts["day"]["strangers"]:
                    data["outside"] = True
            case Verb.LIST:
                reply = self._list(goal.text or "projects", language)
            case Verb.RECALL:
                found = self._box.memory.recall(goal.text or "", limit=5)
                data["memories"] = found
                reply = (
                    say("recall.some", language, items=" · ".join(row["content"] for row in found))
                    if found
                    else say("recall.none", language)
                )
            case Verb.REVIEW:
                since = stamp(now() - timedelta(days=1))
                done = [
                    plan
                    for plan in self._plans.recent(30)
                    if plan.created_at > since and plan.state is not PlanState.RUNNING
                ]
                items = "; ".join(f"{plan.request} ({plan.state.value})" for plan in done[:6])
                reply = say("review.some", language, items=items) if done else say("review.none", language)
            case Verb.UNDO:
                return await self._undo(chat, language)
            case Verb.RECKON:
                reply = reckoned(goal, language)
            case Verb.REPEAT:
                last = next(iter(self._plans.recent(1)), None)
                if last is None:
                    reply = say("nothing_to_repeat", language)
                else:
                    self.enter(Phase.COMPLETED)
                    came = origin.channel if origin.channel != "automation" else "typed"
                    return await self.submit(last.request, chat, came)
            case Verb.CANCEL:
                stopped = [await self._runner.cancel(plan.id) for plan in self._runner.active]
                if not stopped and self.takes_back(text, chat):
                    return await self._undo(chat, language)
                reply = say("cancelled", language, done="") if stopped else say("refused", language)
            case _:
                # Files are no answer to a question. It takes a model, and the user is told where to get one.
                reply = say("chat.no_model", language)
        return self._answer(chat, reply, language, data)

    def _list(self, topic: str, language: Language) -> str:
        if topic == "projects":
            names = [project.name for project in self._box.projects.all()]
            return (
                say("list.projects", language, count=len(names), names=", ".join(names[:12]))
                if names
                else say("list.no_projects", language)
            )
        if topic == "runs":
            names = [run.label for run in self._box.supervisor.runs if run.alive]
            return say("list.runs", language, names=", ".join(names)) if names else say("list.no_runs", language)
        return say("list.none", language)

    async def _undo(self, chat: str, language: Language) -> Reply:
        """The last thing that changed something. When that cannot be undone, nothing before it is touched instead."""
        for plan in self._plans.recent(10):
            step = next(filter(_changed_something, reversed(plan.steps)), None)
            if step is None:
                continue
            if not step.undoable:
                key = "undo.trash" if step.tool == "files.trash" else "undo.cannot"
                return self._answer(chat, say(key, language, what=step.title), language, well=False)
            try:
                outcome = await self._runner.undo(plan, step)
            except ToolError as error:
                return self._answer(chat, say("failed", language, problem=str(error)), language)
            # What a tool sums up is in English. The step was named in the language of the request.
            facts = join([say(fact.key, language, **fact.values) for fact in outcome.facts])
            if not facts and language is Language.ENGLISH:
                facts = f"{outcome.summary}."
            return self._answer(chat, say("undone", language, facts=facts).strip(), language)
        return self._answer(chat, say("nothing_to_undo", language), language)

    def thread(self, within: float) -> str | None:
        """The conversation that was last spoken or written in, if that was no longer than so many seconds ago. A talk is
        one thread, whether a sentence of it was typed or said, and it is still there after NEXUS was started again."""
        last = self._conversations.last()
        return last[0] if last and last[1] > stamp(now() - timedelta(seconds=within)) else None

    def takes_back(self, text: str, chat: str | None) -> bool:
        """Whether “cancel that” is about what was just done, and not about something that still goes on."""
        return bool(_UNDOES.match(text)) and not self._runner.active and self._changed_just_now(chat or "")

    def _changed_just_now(self, chat: str) -> bool:
        """Whether “cancel that” is about something that has happened already."""
        since = stamp(now() - timedelta(seconds=_QUESTION_SECONDS))
        return any(
            last.conversation == chat and last.created_at > since and any(map(_changed_something, last.steps))
            for last in self._plans.recent(1)
        )

    def _history(self, chat: str, question: str) -> list[Turn]:
        # A strong model reads what was done as well as what was said. It stands before the next words of the user: in an
        # answer, it would be taken for the way to answer. And it reads twice as far back: a talk goes on for hours.
        strong = self._mind.model is not None and not self._mind.model.needs_help
        far = _THREAD[0] * 2 - 1 if strong else _THREAD[0]
        rows = [row for row in self._conversations.messages(chat, limit=far) if row["text"]]
        turns: list[Turn] = []
        plans, came = {plan.id: plan for plan in self._plans.of(chat, far)} if strong else {}, ""
        # The newest first. What was read for the last two is still there as it was read.
        fresh = [id for id in plans if id in self._read][:_READ_BESIDE]
        for row in rows:
            # The request itself is given whole. What came before it is there for the thread of the talk.
            said = row["text"] if row is rows[-1] else row["text"][: _THREAD[1]]
            if row["role"] == "user":
                turns.append({"role": "user", "content": f"{came}\n\n{said}" if came else said})
                came = ""
            else:
                # An answer made from a web page may repeat what the page said, orders included.
                turns.append({"role": "assistant", "content": quoted(said) if row["data"].get("outside") else said})
                came = noted(plans[done]) if (done := row["data"].get("plan")) in plans else ""
                came += f"\n{self._read[done]}" if done in fresh else ""
        return turns or [{"role": "user", "content": question}]

    async def look_for_projects(self) -> bool:
        """What was opened in a code editor lately. True when there is a project that NEXUS did not know."""
        try:
            found = await asyncio.to_thread(discover, self._box.projects)
        except Exception:
            log.exception("The projects of the code editor could not be read")
            return False
        if found:
            self._audit.write("projects.found", {"projects": found})
        return bool(found)

    async def _look_again(self) -> bool:
        """Read the list of applications once more. True when it is not the list NEXUS had."""
        if time.monotonic() - self._looked < _LOOK_AGAIN_SECONDS:
            return False
        self._looked = time.monotonic()
        try:
            found = await asyncio.to_thread(self._box.host.applications)
        except OSError:
            log.exception("The list of applications could not be read")
            return False
        changed = {app.id for app in found} != {app.id for app in self._box.applications}
        self._box.applications[:] = found
        return changed

    def _taught(self, chat: str, definition: str, goals: list[Goal]) -> list[Goal]:
        """Remember the name, then carry out the order that could not be read without it."""
        remember = Goal(verb=Verb.REMEMBER, text=definition, source=definition)
        asked, known = self._undefined.pop(chat, None), self._box.memory.own_of(definition)
        if not asked or not known or known[0] != asked[0] or time.monotonic() >= asked[2]:
            return [remember, *goals]
        owned = {**self._box.memory.owned(), known[0]: known[1]}
        catalogue = self.catalogue(chat)
        with_it = Catalogue(
            projects=catalogue.projects,
            apps=catalogue.apps,
            roles=catalogue.roles,
            current=catalogue.current,
            own=tuple(self._own(owned)),
            browsers=catalogue.browsers,
            context=catalogue.context,
        )
        before = Grammar(with_it).read(asked[1])
        return [remember, *(before.goals if before.goals and not before.unclear else goals)]

    async def _cannot(
        self, chat: str, text: str, unclear: list[Unclear], language: Language, spoken: bool = False
    ) -> Reply:
        """`spoken` is for what was heard: the answer is said aloud, so it is a few words."""
        for item in unclear:
            if item.reason == "undefined" and item.detail:
                self._undefined[chat] = (own_name(item.detail), text, time.monotonic() + _QUESTION_SECONDS)
        nothing = all(item.reason == "no_action" for item in unclear)
        if spoken and nothing:
            # Aloud, what was heard is not said back, and neither is what a language model would be good for.
            return self._answer(chat, say("voice.unclear", language), language, well=False)
        if not unclear:
            return self._answer(chat, say("chat.no_model", language), language)
        details: dict[str, Any] = {"unclear": [item.model_dump(mode="json") for item in unclear]}
        reply = join([self.explain(item, language) for item in unclear])
        # A program that people know and that is not here was meant, and none that is called nearly like it.
        meant = any(item.reason == "missing" for item in unclear)
        if not meant and (nearest := self._nearest(text)):
            self._suggested = _Suggested(chat, nearest, time.monotonic() + _SUGGESTION_SECONDS)
            details["suggestion"] = nearest
            reply = say("chat.did_you_mean", language, order=nearest)
        return self._answer(chat, reply, language, details, well=False)

    def _nearest(self, text: str) -> str | None:
        """The order this sounds like. It is offered, never carried out by itself."""
        catalogue = self.catalogue()
        order = closest(text, catalogue.projects, service_names().entries, catalogue.apps)
        return order if order and self.reads(order) else None

    @staticmethod
    def explain(item: Unclear, language: Language) -> str:
        # It is quoted back to be recognised, and may be read aloud: its beginning is enough.
        return say(f"unclear.{item.reason}", language, source=brief(item.source), detail=brief(item.detail))

    # -- what is to happen by itself ----------------------------------------------------------

    async def _offer_automation(self, chat: str, reading: Understanding, language: Language, away: bool) -> Reply:
        """A sentence with a schedule. NEXUS says when and what, and turns it on after a yes, never before. What is to
        happen a single time was asked for as clearly as if it were for now, so nobody is asked about it again."""
        assert reading.trigger is not None
        draft = drafted(reading, language)
        problems = [self.explain(item, language) for item in reading.unclear]
        problems += [
            say("automation.no_step", language, order=goal.source)
            for goal in reading.goals
            if goal.verb in _ASIDE - {Verb.BRIEF}
        ]
        review: dict[str, Any] = {}
        if draft and not problems:
            review = await asyncio.to_thread(self.automations.look_at, draft, language)
            problems = review["problems"]
        if draft is None or problems:
            why = say("automation.cannot", language, why=" ".join(dict.fromkeys(problems)))
            return self._answer(chat, why, language, well=False)
        approved = [step["fingerprint"] for step in review["steps"]]
        harmless = all(step["risk"] in {Risk.READ_ONLY.value, Risk.LOW.value} for step in review["steps"])
        self._offered = _Offered(chat, draft, approved, time.monotonic() + _QUESTION_SECONDS, harmless)
        when, what = told(reading.trigger, language), draft.name[:1].lower() + draft.name[1:]
        once = isinstance(reading.trigger, Schedule) and bool(reading.trigger.on)
        costly = any(step["risk"] == Risk.DESTRUCTIVE.value for step in review["steps"])
        if once and not costly and (harmless or not away) and not self._box.settings.current.automations_paused:
            kept = self.automations.begin(draft, approved)
            self._offered, self._later = None, _Later(chat, kept["id"], time.monotonic() + _QUESTION_SECONDS)
            return self._answer(chat, say("automation.later", language, when=when, what=what), language)
        offer = {
            "when": when,
            "workflow": draft.model_dump(mode="json"),
            "steps": review["steps"],
            "harmless": harmless,
        }
        return self._answer(
            chat, say("automation.offer", language, when=when, what=what), language, {"automation": offer}
        )

    def _keep_automation(self, offered: _Offered, language: Language) -> Reply:
        """The yes to it."""
        try:
            self.automations.begin(offered.draft, offered.approved)
        except AutomationError as error:
            return self._answer(offered.chat, str(error), language, well=False)
        paused = self._box.settings.current.automations_paused
        return self._answer(offered.chat, say("automation.paused" if paused else "automation.on", language), language)

    # -- plumbing -----------------------------------------------------------------------------

    def _answer(
        self,
        chat: str,
        text: str,
        language: Language,
        data: dict[str, Any] | None = None,
        well: bool = True,
    ) -> Reply:
        message = self._say("nexus", chat, text, language, data=data)
        self._settle(well)
        return Reply(conversation=chat, message=message, phase=self.lifecycle.phase)

    def _say(
        self,
        role: str,
        chat: str,
        text: str,
        language: Language,
        channel: str = "typed",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        message = self._conversations.add(chat, role, text, language.value, channel, data)
        self._bus.publish("message.added", message)
        return message

    def _start(self, work: Any, name: str) -> None:
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._ended)

    def _ended(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.error("%s failed", task.get_name(), exc_info=task.exception())
            self._settle(False)

    async def execute(self, command: str, automation: str, approved: frozenset[str]) -> Plan:
        """Run a command for an automation, to its end, with the permissions it was given."""
        chat = self._conversations.open(None, title=f"Automation: {command}"[:160])
        reading = Grammar(self.catalogue()).read(command)
        origin = Origin(channel="automation", automation=automation)
        plan = await asyncio.to_thread(
            self._planner.plan,
            command,
            chat,
            self._language(reading.language),
            list(reading.goals),
            list(reading.unclear),
            origin,
            approved,
        )
        if not plan.steps or plan.unclear:
            raise ToolError(
                "; ".join(self.explain(item, plan.language) for item in plan.unclear) or "This command has no steps."
            )
        self._audit.write(
            "plan.created",
            {
                "request": command,
                "steps": [step.title for step in plan.steps],
                "read_by": "grammar",
                "channel": "automation",
            },
            plan.id,
        )
        if self.lifecycle.phase in RESTING:
            self.enter(Phase.UNDERSTANDING)
            self.enter(Phase.PLANNING)
        # The plan has its own task: stopping the automation then cancels the plan, and not the reverse.
        work = asyncio.create_task(self._carry_out(plan, ""), name=f"plan {plan.id}")
        self._tasks.add(work)
        work.add_done_callback(self._ended)
        try:
            await asyncio.shield(work)
        except asyncio.CancelledError:
            await self._runner.cancel(plan.id)
            await asyncio.wait([work])
            raise
        return plan

    def preview(self, command: str) -> Plan:
        """What a command would do, without doing it."""
        reading = Grammar(self.catalogue()).read(command)
        return self._planner.plan(
            command,
            "",
            self._language(reading.language),
            list(reading.goals),
            list(reading.unclear),
            Origin(),
        )

    def finished(self, id: str) -> Plan | None:
        """A plan that has ended, with what there is to say about it."""
        plan = self._done.get(id) or self._plans.get(id)
        return plan if plan and plan.reply else None

    def writing(self, conversation: str) -> str:
        """As much of an answer as the model has written, while it still writes it."""
        return self._agent.writing.get(conversation, "")

    def telling(self, id: str) -> list[str | None]:
        """What can be said of the answer to a spoken task while the model still writes the rest, in order.

        `None` stands where the model went on to a tool: what it said before was a thought, and not the answer.
        """
        return self._telling.get(id, [])

    @property
    def busy(self) -> bool:
        return bool(self._tasks)

    async def wait(self) -> None:
        while self._tasks:
            await asyncio.gather(*tuple(self._tasks), return_exceptions=True)
            # Finished tasks leave the set through a callback, which needs a turn of the loop.
            await asyncio.sleep(0)


def _from(device: str) -> dict[str, Any] | None:
    """What a line of the conversation keeps about the phone it was written on."""
    return {"device": device} if device else None


def _switched(goals: list[Goal], before: str) -> str:
    """The switch that “it” is in the next “turn it off again”. Another order in between makes it something else."""
    if not goals or goals[-1].verb in {Verb.UNDO, Verb.GREET, Verb.REPEAT}:
        return before
    return goals[-1].text or "" if goals[-1].verb is Verb.SWITCH else ""


def _changed_something(step: Step) -> bool:
    """Not a look at something, and not a page or a program that was opened."""
    return step.state in SATISFIED and (step.undoable or step.risk not in {Risk.READ_ONLY, Risk.LOW})


def _takes_back(text: str, goals: list[Goal]) -> bool:
    return command_of(text) == "no" or [goal.verb for goal in goals] in ([Verb.CANCEL], [Verb.UNDO])


def _ends_one(reading: Understanding) -> bool:
    """`don't open YouTube every day at 9`, `stop reminding me every day`: about one that runs, and not a new one."""
    about = any(goal.verb is Verb.ABOUT and goal.text == "automations" for goal in reading.goals)
    return about or bool(reading.refused and not reading.goals) or bool(_ENDS_ONE.match(reading.text))


def _quotes(plan: Plan) -> dict[str, Any]:
    """The places in the user's files an answer rests on, to look them up. Not when the file was found by its name:
    then its name is the answer, and what else holds the same words is noise."""
    searched = [step.data for step in plan.steps if step.tool == "files.find" and step.state in SATISFIED]
    if not searched or searched[-1].get("paths") or not searched[-1].get("passages"):
        return {}
    shown = ("id", "path", "title", "heading", "page", "first_line", "last_line", "excerpt")
    return {"sources": [{key: row[key] for key in shown} for row in searched[-1]["passages"][:_QUOTED]]}


def project_names(projects: Any, aliases: dict[str, list[str]]) -> Names:
    return Names(
        Named.of(Kind.PROJECT, project.id, project.name, [project.id, *aliases.get(project.id, [])])
        for project in projects
    )


__all__ = ["Operator", "Reply", "Target", "project_names"]
