"""Runs automations: once per cause, never on top of themselves, never because of themselves."""

import asyncio
import contextlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from nexus.application.briefing import Briefing
from nexus.application.bus import Bus
from nexus.application.monitor import Alarm
from nexus.application.operator import Operator
from nexus.application.say import say
from nexus.application.starters import told
from nexus.domain.clock import new_id, now, stamp
from nexus.domain.language.types import Language, Schedule, Threshold
from nexus.domain.plan import Plan, PlanState, Risk
from nexus.domain.workflow import (
    GRACE,
    MIN_INTERVAL,
    AutomationError,
    BriefingNode,
    CommandNode,
    ConditionNode,
    FileChange,
    Node,
    NotifyNode,
    SystemEvent,
    Workflow,
    next_time,
    the_once,
)
from nexus.infrastructure.database.engine import Database
from nexus.infrastructure.database.repositories import Notifications
from nexus.infrastructure.database.tables import Automation, AutomationNode, AutomationRun
from nexus.infrastructure.machine import Vitals
from nexus.security.audit import AuditTrail
from nexus.security.policy import fingerprint
from nexus.settings import SettingsStore
from nexus.tools.base import ToolError

log = logging.getLogger(__name__)


class Automations:
    def __init__(
        self,
        database: Database,
        bus: Bus,
        operator: Operator,
        briefing: Briefing,
        notifications: Notifications,
        audit: AuditTrail,
        settings: SettingsStore,
    ) -> None:
        self._database, self._bus, self._operator, self._briefing = (
            database,
            bus,
            operator,
            briefing,
        )
        self._notifications, self._audit, self._settings = notifications, audit, settings
        self._due: dict[tuple[str, str], datetime] = {}
        self._alarms: dict[tuple[str, str], Alarm] = {}
        self._running: dict[str, asyncio.Task[None]] = {}
        self._last_start: dict[str, datetime] = {}
        # Each watcher has its own flag, so one of them reading it does not hide it from the other.
        self._changed = asyncio.Event()
        self._files_changed = asyncio.Event()

    # -- keeping them -------------------------------------------------------------------------

    def all(self) -> list[dict[str, Any]]:
        with self._database.session() as session:
            rows = list(session.scalars(select(Automation).order_by(Automation.created_at.desc())))
            return [self._view(row) for row in rows]

    def get(self, id: str) -> dict[str, Any] | None:
        with self._database.session() as session:
            row = session.get(Automation, id)
            return self._view(row) if row else None

    def save(self, workflow: Workflow, id: str | None = None) -> dict[str, Any]:
        """Any change turns the automation off: what was approved is not what would run now."""
        with self._database.session() as session:
            row = session.get(Automation, id) if id else None
            if id and row is None:
                raise AutomationError("This automation does not exist any more.")
            if row is None:
                row = Automation(id=new_id("auto"), created_at=stamp())
                session.add(row)
            row.name, row.summary, row.enabled, row.approved, row.updated_at = (
                workflow.name,
                workflow.summary,
                False,
                [],
                stamp(),
            )
            row.nodes.clear()
            session.flush()
            row.nodes = [
                AutomationNode(
                    position=position,
                    key=node.key,
                    kind=node.kind,
                    label=node.label,
                    config=node.config,
                    after=node.after,
                    x=node.x,
                    y=node.y,
                )
                for position, node in enumerate(workflow.nodes)
            ]
            session.flush()
            view = self._view(row)
        self._refresh()
        return view

    def remove(self, id: str) -> bool:
        with self._database.session() as session:
            row = session.get(Automation, id)
            if row is None:
                return False
            session.delete(row)
        self._refresh()
        return True

    def review(self, id: str) -> dict[str, Any]:
        return self.look_at(self._workflow(id))

    def look_at(self, workflow: Workflow, language: Language = Language.ENGLISH) -> dict[str, Any]:
        """Everything it would do, with what each step touches, before it is turned on."""
        steps: list[dict[str, Any]] = []
        problems: list[str] = []
        for node in workflow.nodes:
            if node.kind != "command":
                continue
            config = CommandNode.model_validate(node.config)
            plan = self._operator.preview(config.command)
            problems += [self._operator.explain(item, language) for item in plan.unclear]
            if not plan.steps and not plan.unclear:
                problems.append(say("automation.no_step", language, order=config.command))
            for step in plan.steps:
                if step.risk is Risk.DESTRUCTIVE:
                    problems.append(say("automation.undo", language, step=step.title))
                if step.decision == "deny":
                    problems.append(say("automation.denied", language, step=step.title, reason=step.reason))
                steps.append(
                    {
                        "node": node.key,
                        "title": step.title,
                        "tool": step.tool,
                        "risk": step.risk.value,
                        "scope": step.scope_label,
                        "fingerprint": fingerprint(step.tool, step.params, step.scope),
                    }
                )
        return {"steps": steps, "problems": problems}

    def enable(self, id: str, approved: list[str]) -> dict[str, Any]:
        """Turn it on with exactly the steps the user has just seen."""
        review = self.review(id)
        if review["problems"]:
            raise AutomationError(review["problems"][0])
        expected = {step["fingerprint"] for step in review["steps"]}
        if expected != set(approved):
            raise AutomationError("The steps changed since you reviewed them. Look at them again.")
        with self._database.session() as session:
            row = session.get(Automation, id)
            assert row is not None
            row.enabled, row.approved = True, sorted(expected)
            view = self._view(row)
        self._audit.write(
            "automation.enabled",
            {"name": view["name"], "steps": [step["title"] for step in review["steps"]]},
        )
        self._refresh()
        return view

    def begin(self, workflow: Workflow, approved: list[str]) -> dict[str, Any]:
        """Keep it and turn it on at once, with exactly the steps that were shown. The same sentence, said again,
        does not make a second one."""
        kept = next((row["id"] for row in self.all() if row["summary"] and row["summary"] == workflow.summary), None)
        id = self.save(workflow, kept)["id"]
        try:
            return self.enable(id, approved)
        except AutomationError:
            self.remove(id)
            raise

    def disable(self, id: str) -> dict[str, Any] | None:
        with self._database.session() as session:
            row = session.get(Automation, id)
            if row is None:
                return None
            row.enabled = False
            view = self._view(row)
        self._refresh()
        return view

    def _refresh(self) -> None:
        self._due.clear()
        self._alarms.clear()
        self._changed.set()
        self._files_changed.set()
        self._bus.publish("automations.changed", {})

    def _workflow(self, id: str) -> Workflow:
        found = self.get(id)
        if found is None:
            raise AutomationError("This automation does not exist any more.")
        return Workflow(
            name=found["name"],
            summary=found["summary"],
            nodes=[Node.model_validate(node) for node in found["nodes"]],
        )

    def _view(self, row: Automation) -> dict[str, Any]:
        nodes = [
            {
                "key": node.key,
                "kind": node.kind,
                "label": node.label,
                "config": node.config,
                "after": node.after,
                "x": node.x,
                "y": node.y,
            }
            for node in row.nodes
        ]
        workflow = Workflow(name=row.name, summary=row.summary, nodes=[Node.model_validate(node) for node in nodes])
        times = [
            moment
            for _, starter in workflow.starters()
            if isinstance(starter, Schedule) and (moment := next_time(starter, now()))
        ]
        said = [told(starter) for _, starter in workflow.starters()]
        return {
            "id": row.id,
            "name": row.name,
            "summary": row.summary,
            "enabled": row.enabled,
            "approved": row.approved,
            "nodes": nodes,
            "when": said,
            "next_run": stamp(min(times)) if times and row.enabled else None,
            "running": row.id in self._running,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }

    def history(self, id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query = select(AutomationRun).order_by(AutomationRun.started_at.desc()).limit(limit)
        if id:
            query = query.where(AutomationRun.automation_id == id)
        with self._database.session() as session:
            return [
                {
                    "id": row.id,
                    "automation": row.automation_id,
                    "cause": row.cause,
                    "state": row.state,
                    "nodes": row.nodes,
                    "error": row.error,
                    "started_at": row.started_at,
                    "finished_at": row.finished_at,
                }
                for row in session.scalars(query)
            ]

    def interrupt_unfinished(self) -> None:
        with self._database.session() as session:
            for row in session.scalars(select(AutomationRun).where(AutomationRun.state == "running")):
                row.state, row.error, row.finished_at = "interrupted", "NEXUS was closed.", stamp()

    # -- what starts them ---------------------------------------------------------------------

    async def watch(self) -> None:
        """Time, readings, files and events. Everything goes through `start`, which has the guards."""
        async with asyncio.TaskGroup() as group:
            group.create_task(self._watch_time())
            group.create_task(self._watch_files())
            group.create_task(self._watch_events())

    def _enabled(self) -> list[tuple[dict[str, Any], Workflow]]:
        if self._settings.current.automations_paused:
            return []
        rows = [row for row in self.all() if row["enabled"]]
        return [
            (
                row,
                Workflow(name=row["name"], nodes=[Node.model_validate(node) for node in row["nodes"]]),
            )
            for row in rows
        ]

    async def _watch_time(self) -> None:
        while True:
            self._changed.clear()
            moment = now()
            for row, workflow in self._enabled():
                for key, starter in workflow.starters():
                    if isinstance(starter, Schedule):
                        due = self._due.get((row["id"], key))
                        if once := the_once(starter):
                            self._once(row["id"], key, workflow.name, once, moment)
                            continue
                        if due is None:
                            following = next_time(starter, moment)
                            if following:
                                self._due[(row["id"], key)] = following
                        elif due <= moment:
                            if moment - due <= GRACE:
                                self.start(row["id"], told(starter))
                            following = next_time(starter, moment)
                            if following:
                                self._due[(row["id"], key)] = following
            pause = min([30.0, *(max(0.05, (due - now()).total_seconds()) for due in self._due.values())])
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(pause):
                    await self._changed.wait()

    def _once(self, id: str, key: str, name: str, due: datetime, moment: datetime) -> None:
        """Something for a single time: it runs then, and is gone when it is done."""
        if due > moment:
            self._due[(id, key)] = due
        elif id in self._running:
            self._due.pop((id, key), None)
        elif id in self._last_start:
            self.remove(id)
        elif moment - due <= GRACE:
            self._due.pop((id, key), None)
            self.start(id, f"{due.astimezone():%H:%M}")
        else:
            # The computer was off, or asleep. Hours later nobody wants it any more, but they may want to know.
            self._bus.publish(
                "notification",
                self._notifications.add("automation", f"{name}: the computer was not on at {due.astimezone():%H:%M}"),
            )
            self.remove(id)

    def on_vitals(self, vitals: Vitals) -> None:
        for row, workflow in self._enabled():
            for key, starter in workflow.starters():
                if not isinstance(starter, Threshold):
                    continue
                value = getattr(vitals, starter.metric)
                if value is None:
                    continue
                alarm = self._alarms.setdefault((row["id"], key), Alarm(starter.hold_seconds))
                over = value > starter.value if starter.above else value < starter.value
                clear = value < starter.value - 5 if starter.above else value > starter.value + 5
                if alarm.update(over, clear, vitals.at) == "raised":
                    self.start(row["id"], f"{starter.metric} at {value:.0f}%")

    async def _watch_files(self) -> None:
        from watchfiles import awatch

        while True:
            self._files_changed.clear()
            wanted: dict[str, list[tuple[str, FileChange]]] = {}
            for row, workflow in self._enabled():
                for _, starter in workflow.starters():
                    if isinstance(starter, FileChange) and Path(starter.folder).expanduser().is_dir():
                        wanted.setdefault(str(Path(starter.folder).expanduser()), []).append((row["id"], starter))
            if not wanted:
                await self._files_changed.wait()
                continue
            stop = asyncio.Event()

            async def until_changed(stop: asyncio.Event = stop) -> None:
                await self._files_changed.wait()
                stop.set()

            waiter = asyncio.create_task(until_changed())
            try:
                async for changes in awatch(*wanted, stop_event=stop, recursive=False, debounce=1200, step=200):
                    for folder, listeners in wanted.items():
                        names = [Path(path).name for _, path in changes if str(Path(path).parent) == folder]
                        for id, starter in listeners:
                            hit = next((name for name in names if starter.matches(name)), None)
                            if hit:
                                self.start(id, f"{hit} changed")
            finally:
                waiter.cancel()

    async def _watch_events(self) -> None:
        self._on_event("nexus_started", "NEXUS started")
        async with self._bus.subscribe() as queue:
            while True:
                event = await queue.get()
                if (
                    event.type == "run.exited"
                    and event.data.get("exit_code") not in (0, None)
                    and event.data.get("role") != "tests"
                ):
                    self._on_event("program_stopped", f"{event.data['label']} stopped")
                elif (
                    event.type == "plan.finished"
                    and event.data["state"] == PlanState.FAILED.value
                    and event.data["origin"]["automation"] is None
                ):
                    # Plans of automations are left out. Otherwise one failure could start itself again.
                    self._on_event("plan_failed", f"“{event.data['request'][:60]}” failed")

    def _on_event(self, name: str, cause: str) -> None:
        for row, workflow in self._enabled():
            if any(isinstance(starter, SystemEvent) and starter.event == name for _, starter in workflow.starters()):
                self.start(row["id"], cause)

    # -- running them -------------------------------------------------------------------------

    def start(self, id: str, cause: str) -> str | None:
        """Begin a run, unless one is going on or has only just begun. Returns the run's id."""
        previous = self._last_start.get(id)
        if id in self._running or (previous and now() - previous < MIN_INTERVAL and cause != "Started by you"):
            log.info("Automation %s was not started again: %s", id, cause)
            return None
        found = self.get(id)
        if found is None:
            return None
        run = new_id("run")
        with self._database.session() as session:
            session.add(
                AutomationRun(
                    id=run,
                    automation_id=id,
                    cause=cause[:160],
                    state="running",
                    nodes={},
                    started_at=stamp(),
                )
            )
        self._last_start[id] = now()
        task = asyncio.create_task(self._run(id, run, cause), name=f"automation {found['name']}")
        self._running[id] = task
        task.add_done_callback(lambda _: self._running.pop(id, None))
        self._bus.publish("automation.started", {"id": id, "run": run, "cause": cause, "name": found["name"]})
        return run

    async def cancel(self, id: str) -> bool:
        task = self._running.get(id)
        if task is None:
            return False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return True

    async def _run(self, id: str, run: str, cause: str) -> None:
        workflow = self._workflow(id)
        found = self.get(id)
        approved = frozenset(found["approved"]) if found and found["enabled"] else frozenset()
        states: dict[str, dict[str, Any]] = {}
        state, error = "completed", None
        try:
            for node in workflow.ordered():
                if node.kind == "trigger":
                    states[node.key] = {"state": "done", "detail": cause}
                elif not self._reached(node, states):
                    states[node.key] = {"state": "skipped"}
                else:
                    states[node.key] = {"state": "running"}
                    self._record(run, states)
                    states[node.key] = await self._node(id, node, approved)
                    if states[node.key]["state"] == "failed":
                        state, error = "failed", states[node.key].get("detail")
                self._record(run, states)
        except asyncio.CancelledError:
            state, error = "cancelled", None
            for value in states.values():
                if value["state"] == "running":
                    value["state"] = "cancelled"
            raise
        except Exception as problem:
            log.exception("Automation %s failed", id)
            state, error = "failed", str(problem)
        finally:
            self._record(run, states, state, error)
            self._bus.publish(
                "automation.finished",
                {"id": id, "run": run, "state": state, "error": error, "name": workflow.name},
            )
            if state == "failed":
                self._bus.publish(
                    "notification",
                    self._notifications.add(
                        "automation",
                        f"{workflow.name} did not finish",
                        error or "",
                        {"automation": id},
                    ),
                )

    @staticmethod
    def _reached(node: Node, states: dict[str, dict[str, Any]]) -> bool:
        """A node runs when at least one of its links leads to it and none of them failed."""
        open_links = 0
        for link in node.after:
            source, _, branch = link.partition(":")
            before = states.get(source, {})
            if before.get("state") == "failed" and not before.get("go_on"):
                return False
            if before.get("state") in {"done", "failed"} and (not branch or before.get("branch") == branch):
                open_links += 1
        return open_links > 0

    async def _node(self, id: str, node: Node, approved: frozenset[str]) -> dict[str, Any]:
        config = node.settings
        if isinstance(config, ConditionNode):
            vitals = await asyncio.to_thread(self._operator._box.monitor.sample)
            reading = getattr(vitals, config.reading)
            holds = config.holds(reading)
            return {
                "state": "done",
                "branch": "yes" if holds else "no",
                "detail": f"{config.reading} is {reading:.0f}%" if reading is not None else "No reading",
            }
        if isinstance(config, NotifyNode):
            self._bus.publish("notification", self._notifications.add("reminder", config.text, "", {"automation": id}))
            return {"state": "done"}
        if isinstance(config, BriefingNode):
            facts = await self._briefing.collect()
            text = self._briefing.tell(facts, Language(config.language))
            self._bus.publish("notification", self._notifications.add("briefing", text, "", {"briefing": facts}))
            return {"state": "done", "detail": text}
        assert isinstance(config, CommandNode)
        detail = ""
        for attempt in range(config.retries + 1):
            if attempt:
                await asyncio.sleep(min(60, 2**attempt))
            try:
                async with asyncio.timeout(config.timeout_seconds):
                    plan: Plan = await self._operator.execute(config.command, id, approved)
            except ToolError as error:
                detail = str(error)
                continue
            except TimeoutError:
                detail = f"It took longer than {config.timeout_seconds} seconds."
                continue
            if plan.state is PlanState.COMPLETED:
                return {
                    "state": "done",
                    "plan": plan.id,
                    "detail": plan.reply,
                    "attempts": attempt + 1,
                }
            detail = plan.reply
        return {
            "state": "failed",
            "detail": detail,
            "attempts": config.retries + 1,
            "go_on": config.on_failure == "continue",
        }

    def _record(self, run: str, states: dict[str, Any], state: str | None = None, error: str | None = None) -> None:
        with self._database.session() as session:
            row = session.get(AutomationRun, run)
            if row is None:
                return  # the automation was deleted while it ran
            row.nodes = {key: dict(value) for key, value in states.items()}
            if state:
                row.state, row.error, row.finished_at = state, error, stamp()
        self._bus.publish("automation.progress", {"run": run, "nodes": states, "state": state or "running"})

    async def close(self) -> None:
        for id in list(self._running):
            await self.cancel(id)
