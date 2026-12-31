"""Builds the application once. Every part receives what it needs; nothing reaches for a global."""

import asyncio
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from nexus.application import diagnostics
from nexus.application.agent import Agent
from nexus.application.automations import Automations
from nexus.application.briefing import Briefing
from nexus.application.bus import Bus
from nexus.application.day import Day
from nexus.application.knowledge import Knowledge
from nexus.application.memory import MemoryService
from nexus.application.monitor import Monitor
from nexus.application.operator import Operator, project_names
from nexus.application.planner import Planner
from nexus.application.reminders import Reminders
from nexus.application.runner import Runner
from nexus.application.timing import Speed
from nexus.application.updates import Updates
from nexus.domain.clock import now, stamp
from nexus.infrastructure import hardware
from nexus.infrastructure.database import Database
from nexus.infrastructure.database.repositories import (
    Conversations,
    Metrics,
    Notifications,
    Phones,
    Plans,
    Projects,
    SettingsTable,
    Tools,
)
from nexus.infrastructure.detect import find_projects, read_project
from nexus.infrastructure.downloads import Downloads
from nexus.infrastructure.hands import Hands, current_hands
from nexus.infrastructure.hosts import Application, Host, current_host
from nexus.infrastructure.pace import hurry
from nexus.infrastructure.shell import Shell
from nexus.infrastructure.sound import Loudspeaker, Microphone, SystemLoudspeaker, SystemMicrophone
from nexus.infrastructure.supervisor import Supervisor
from nexus.infrastructure.vision import Camera, Reader, ScreenCamera, Vision
from nexus.infrastructure.web import Web
from nexus.phone.link import PhoneLink
from nexus.phone.network import Network
from nexus.phone.orders import Orders
from nexus.phone.parcels import Parcels
from nexus.phone.sight import Sight
from nexus.phone.speech import Speech
from nexus.providers import LanguageModel, Mind
from nexus.security import AuditTrail, Policy
from nexus.security.secrets import SecretStore, secret_store
from nexus.settings import Paths, SettingsStore
from nexus.tools import Registry, Toolbox, build_registry
from nexus.voice.assistant import Assistant
from nexus.voice.engine import VoiceEngine
from nexus.voice.recorder import Recorder, heard_is_kept

log = logging.getLogger(__name__)
# Seconds after the start before anything heavy is done that nobody asked for.
_QUIET_MOMENT = 40.0


@dataclass
class Nexus:
    paths: Paths
    database: Database
    bus: Bus
    settings: SettingsStore
    secrets: SecretStore
    audit: AuditTrail
    policy: Policy
    registry: Registry
    tools: Tools
    box: Toolbox
    projects: Projects
    conversations: Conversations
    plans: Plans
    metrics: Metrics
    notifications: Notifications
    supervisor: Supervisor
    monitor: Monitor
    memory: MemoryService
    knowledge: Knowledge
    reminders: Reminders
    downloads: Downloads
    mind: Mind
    vision: Vision
    voice: VoiceEngine
    planner: Planner
    runner: Runner
    briefing: Briefing
    operator: Operator
    agent: Agent
    automations: Automations
    shell: Shell
    assistant: Assistant
    updates: Updates
    phone: PhoneLink
    recorder: Recorder
    _background: list[asyncio.Task[Any]] = field(default_factory=list)

    def tidy(self) -> None:
        """Let go of what is older than the user wants to keep."""
        # A line of an older version about what NEXUS did fades when nobody looked at it for half a year.
        self.memory.tidy(180)
        if days := self.settings.current.retention.conversations_days:
            self.forget_conversations(stamp(now() - timedelta(days=days)), "conversations.expired")

    def forget_conversations(self, before: str | None = None, kind: str = "conversations.cleared") -> int:
        """Delete conversations with their plans, except where a plan is still at work. The sealed log keeps the count."""
        busy = {plan.conversation for plan in self.runner.active}
        removed = self.conversations.clear(before, busy)
        if removed:
            self.audit.write(kind, {"count": removed})
        return removed

    async def _keep_house(self) -> None:
        while True:
            await asyncio.sleep(3600)
            self.tidy()
            await self.operator.look_for_projects()

    async def _get_ready(self) -> None:
        """A model on this computer reads instructions that are new to it: after an update, and once it was chosen."""
        await asyncio.sleep(_QUIET_MOMENT)
        async with self.bus.subscribe() as events:
            while True:
                await self.agent.get_ready()
                while (await events.get()).type not in {"settings.changed", "downloads.changed"}:
                    pass

    async def _follow_downloads(self) -> None:
        """Somebody pressed “Get it” on a better model. It is used from the moment it is here."""
        async with self.bus.subscribe() as events:
            while True:
                if (await events.get()).type == "downloads.changed" and await self.mind.upgrade():
                    self.bus.publish("settings.changed", self.settings.current)

    async def start(self) -> None:
        """Close what a crash left open, then begin to watch."""
        interrupted = self.plans.interrupt_unfinished()
        self.automations.interrupt_unfinished()
        if interrupted:
            self.audit.write("nexus.recovered", {"plans": interrupted})
        self.tidy()
        self.monitor.observers.append(self.automations.on_vitals)
        for work, name in (
            (self.monitor.watch(), "monitor"),
            (self.reminders.watch(), "reminders"),
            (self.automations.watch(), "automations"),
            (self.assistant.run(), "assistant"),
            (self.phone.run(), "phone link"),
            (self._keep_house(), "housekeeping"),
            (self._get_ready(), "the model"),
            (self._follow_downloads(), "a better model"),
        ):
            task = asyncio.create_task(work, name=name)
            task.add_done_callback(_report)
            self._background.append(task)
        loop = asyncio.get_running_loop()
        self.secrets.answered = lambda: loop.call_soon_threadsafe(self._opened)
        self.keep(self._look_around(), "what is on this computer")
        self.configure_shell()

    def keep(self, work: Coroutine[Any, Any, Any], name: str) -> None:
        """Run something beside the request that asked for it, and end it with the service."""
        task = asyncio.create_task(work, name=name)
        task.add_done_callback(_report)
        task.add_done_callback(self._forget)
        self._background.append(task)

    def _forget(self, task: asyncio.Task[Any]) -> None:
        if task in self._background:
            self._background.remove(task)

    def _opened(self) -> None:
        """The system has said whether NEXUS gets its keys. The chosen service may have waited for one."""

        async def look_again() -> None:
            await self.mind.reconfigure()
            self.bus.publish("mind.changed", {})

        self.keep(look_again(), "the keys")

    def configure_shell(self) -> None:
        chosen = self.settings.current
        self.shell.configure(chosen.shortcut, chosen.stop_shortcut, chosen.start_with_system)

    async def _look_around(self) -> None:
        """What is on this computer: its programs, the projects somebody works on, and the editor for them."""
        await asyncio.to_thread(self.refresh_applications)
        await self.operator.look_for_projects()
        await asyncio.to_thread(self.box.host.editor, self.settings.current.editor)

    def refresh_applications(self) -> None:
        try:
            self.box.applications[:] = self.box.host.applications()
        except OSError:
            log.exception("The list of applications could not be read")

    def scan(self, root: Path) -> list[dict[str, Any]]:
        """Register every project under a folder. Files are read, nothing is executed."""
        return [self.projects.save(read_project(path)).model_dump(mode="json") for path in find_projects(root)]

    async def close(self) -> None:
        for task in self._background:
            task.cancel()
        await asyncio.gather(*self._background, return_exceptions=True)
        await self.phone.close()
        await self.automations.close()
        for plan in self.runner.active:
            await self.runner.cancel(plan.id)
        await self.operator.wait()
        await self.supervisor.stop_all()
        await self.box.web.close()
        await self.mind.close()
        await asyncio.to_thread(self.voice.release)
        self.database.close()


def _report(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and task.exception():
        log.error("%s stopped", task.get_name(), exc_info=task.exception())


def build(
    home: Path | None = None,
    *,
    host: Host | None = None,
    hands: Hands | None = None,
    model: LanguageModel | None = None,
    spare: LanguageModel | None = None,
    camera: Camera | None = None,
    reader: Reader | None = None,
    applications: list[Application] | None = None,
    microphone: Microphone | None = None,
    loudspeaker: Loudspeaker | None = None,
    network: Network | None = None,
    web: Web | None = None,
    day: Callable[[SettingsStore, SecretStore, Web], Day] = Day,
    in_memory: bool = False,
) -> Nexus:
    diagnostics.watch()
    paths = Paths(home)
    database = Database(None if in_memory else paths.database)
    bus = Bus()
    settings = SettingsStore(SettingsTable(database))
    secrets = secret_store()
    audit, registry = AuditTrail(database), build_registry()
    policy = Policy(database, lambda: settings.current.trust)
    tools, projects, conversations = Tools(database), Projects(database), Conversations(database)
    plans, metrics, notifications = Plans(database), Metrics(database), Notifications(database)
    tools.sync((tool["name"], tool["risk"], tool["summary"]) for tool in registry.describe())
    downloads = Downloads(paths.models, bus)
    mind = Mind(settings, secrets, downloads, model, spare)
    mind.is_back = lambda: bus.publish("mind.changed", {})
    supervisor = Supervisor(bus)
    monitor = Monitor(bus, settings, metrics, notifications)
    aliases: dict[str, list[str]] = {}
    memory = MemoryService(database, lambda: project_names(projects.all(), aliases))
    knowledge = Knowledge(database, bus, settings, mind)
    reminders = Reminders(bus, notifications)
    hands = hands or current_hands()
    vision = Vision(settings, bus, camera or ScreenCamera(hands), reader)
    web = web or Web()
    box = Toolbox(
        bus=bus,
        host=host or current_host(),
        supervisor=supervisor,
        projects=projects,
        monitor=monitor,
        memory=memory,
        knowledge=knowledge,
        reminders=reminders,
        settings=settings,
        mind=mind,
        vision=vision,
        hands=hands,
        applications=applications or [],
        web=web,
        day=day(settings, secrets, web),
        data_folder=paths.data,
    )
    planner = Planner(registry, policy, box)
    planner.disabled = tools.disabled()
    runner = Runner(registry, policy, audit, plans, bus, box)
    briefing = Briefing(box, plans)
    agent = Agent(registry, planner, runner, mind, box, audit, bus)
    operator = Operator(box, planner, runner, mind, briefing, conversations, plans, audit, bus, agent)
    automations = operator.automations = Automations(database, bus, operator, briefing, notifications, audit, settings)
    voice = VoiceEngine(downloads, settings)
    voice.reads, voice.begun = operator.reads, operator.begun
    voice.names, voice.meant = operator.names, operator.as_meant
    voice.owner.changed = lambda known: audit.write("voice.learned" if known else "voice.forgotten", {})
    shell = Shell()
    # Whoever goes to the computer because the phone sent them there finds the question in front of them.
    runner.on_desk = lambda: shell.summon("overlay")
    recorder = Recorder(
        None if in_memory else paths.logs,
        lambda: heard_is_kept(settings.current.keep_heard_until),
        busy=lambda: round(monitor.latest.cpu) if monitor.history else None,
    )
    speed = Speed(recorder, lambda: mind.model, lambda: monitor.latest, lambda: monitor.busiest(limit=6))
    monitor.answers = speed.told
    assistant = Assistant(
        bus,
        settings,
        voice,
        operator,
        runner,
        shell,
        microphone or SystemMicrophone(),
        loudspeaker or SystemLoudspeaker(),
        recorder=recorder,
        pace=hurry,
        room=hardware.plenty,
    )
    orders, parcels = Orders(operator, runner, conversations, audit), Parcels(box.places.folders["downloads"])
    speech = Speech(voice, settings, operator, runner, orders, assistant)
    sight = Sight(
        monitor, runner, operator, assistant, conversations, orders.thread, parcels.offers, lambda: speech.hears
    )
    phone = PhoneLink(
        SettingsTable(database),
        Phones(database),
        secrets,
        bus,
        audit,
        notifications,
        sight.now,
        orders,
        parcels,
        speech,
        network,
        tray=shell.phone,
    )
    runner.phone_may, box.phones, box.shell = phone.may, phone, shell
    return Nexus(
        paths,
        database,
        bus,
        settings,
        secrets,
        audit,
        policy,
        registry,
        tools,
        box,
        projects,
        conversations,
        plans,
        metrics,
        notifications,
        supervisor,
        monitor,
        memory,
        knowledge,
        reminders,
        downloads,
        mind,
        vision,
        voice,
        planner,
        runner,
        briefing,
        operator,
        agent,
        automations,
        shell,
        assistant,
        Updates(paths.data / "updates", bus, shell),
        phone,
        recorder,
    )
