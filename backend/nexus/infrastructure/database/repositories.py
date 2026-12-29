"""The only place that knows how domain objects are stored."""

import json
from collections.abc import Collection, Iterable, Sequence
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from nexus.domain.clock import new_id, stamp
from nexus.domain.language.types import Language, Unclear
from nexus.domain.plan import FINISHED, Evidence, Origin, Plan, PlanState, Risk, Step, StepState
from nexus.infrastructure.database.engine import Database, changed
from nexus.infrastructure.database.tables import (
    Conversation,
    ExecutionPlan,
    ExecutionRun,
    ExecutionStep,
    Message,
    Notification,
    Phone,
    ProjectRow,
    ProjectService,
    Setting,
    SystemMetric,
    ToolRow,
)
from nexus.infrastructure.detect import Need, Project, Task
from nexus.security.redaction import redact


class Repository:
    def __init__(self, database: Database) -> None:
        self.database = database


class Conversations(Repository):
    def open(self, id: str | None = None, title: str = "") -> str:
        """The given conversation, or a new one."""
        with self.database.session() as session:
            if id and session.get(Conversation, id):
                return id
            row = Conversation(
                id=new_id("chat"),
                title=title[:160] or "New conversation",
                created_at=stamp(),
                updated_at=stamp(),
            )
            session.add(row)
            return row.id

    def add(
        self,
        conversation: str,
        role: str,
        body: str,
        language: str = "en",
        channel: str = "typed",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.database.session() as session:
            row = Message(
                id=new_id("msg"),
                conversation_id=conversation,
                role=role,
                text=body,
                language=language,
                channel=channel,
                data=data or {},
                created_at=stamp(),
            )
            session.add(row)
            session.execute(
                update(Conversation).where(Conversation.id == conversation).values(updated_at=row.created_at)
            )
            return _message(row)

    def rewrite(self, id: str, body: str, language: str) -> dict[str, Any] | None:
        """Another text for a line that is there already: the sentence behind it went on. What NEXUS answered to the
        first half of it goes."""
        with self.database.session() as session:
            row = session.get(Message, id)
            if row is None:
                return None
            later = Message.created_at >= row.created_at
            session.execute(
                delete(Message).where(Message.conversation_id == row.conversation_id, Message.role == "nexus", later)
            )
            row.text, row.language = body, language
            return _message(row)

    def messages(self, conversation: str, limit: int = 200) -> list[dict[str, Any]]:
        with self.database.session() as session:
            rows = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation)
                # Two lines of one millisecond stay in the order they were written: an answer after its question.
                .order_by(Message.created_at.desc(), text("rowid DESC"))
                .limit(limit)
            ).all()
            return [_message(row) for row in reversed(rows)]

    def last(self, id: str | None = None) -> tuple[str, str] | None:
        """The latest conversation, or this one if it is still there, and when something was last said in it."""
        query = select(Conversation.id, Conversation.updated_at)
        query = query.where(Conversation.id == id) if id else query.order_by(Conversation.updated_at.desc()).limit(1)
        with self.database.session() as session:
            row = session.execute(query).first()
            return (row[0], row[1]) if row else None

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.database.session() as session:
            counts = (
                select(Message.conversation_id, func.count().label("size")).group_by(Message.conversation_id).subquery()
            )
            rows = session.execute(
                select(Conversation, counts.c.size)
                .join(counts, counts.c.conversation_id == Conversation.id)
                .order_by(Conversation.updated_at.desc())
                .limit(limit)
            )
            return [
                {"id": row.id, "title": row.title, "updated_at": row.updated_at, "messages": size} for row, size in rows
            ]

    def remove(self, id: str) -> bool:
        with self.database.session() as session:
            return bool(changed(session.execute(delete(Conversation).where(Conversation.id == id))))

    def clear(self, before: str | None = None, keep: Collection[str] = ()) -> int:
        """Delete conversations with their messages and plans: all of them, or those not written to since `before`.

        `keep` names the ones that stay whatever their age: a plan of theirs is still at work.
        """
        gone = delete(Conversation).where(Conversation.id.not_in(keep))
        if before is not None:
            gone = gone.where(Conversation.updated_at < before)
        with self.database.session() as session:
            return changed(session.execute(gone))


def _message(row: Message) -> dict[str, Any]:
    return {
        "id": row.id,
        "conversation": row.conversation_id,
        "role": row.role,
        "text": row.text,
        "language": row.language,
        "channel": row.channel,
        "data": row.data,
        "created_at": row.created_at,
    }


class Plans(Repository):
    def save(self, plan: Plan) -> None:
        """Write the plan and its steps. Runs are appended by `record`."""
        with self.database.session() as session:
            row = session.get(ExecutionPlan, plan.id)
            if row is None:
                row = ExecutionPlan(
                    id=plan.id,
                    conversation_id=plan.conversation,
                    # What was typed may hold a password. The running plan keeps it, the file does not.
                    request=str(redact(plan.request)),
                    language=plan.language.value,
                    channel=plan.origin.channel,
                    read_by=plan.origin.by,
                    automation_id=plan.origin.automation,
                    unclear=[item.model_dump(mode="json") for item in plan.unclear],
                    created_at=plan.created_at,
                    state=plan.state.value,
                )
                session.add(row)
            states = {step.id: step for step in plan.steps}
            for stored in row.steps:
                step = states.pop(stored.key)
                stored.state, stored.decision, stored.reason = (
                    step.state.value,
                    step.decision,
                    step.reason,
                )
            # A plan that a model makes as it goes gets its steps one at a time.
            for position, step in enumerate(plan.steps):
                if step.id in states:
                    row.steps.append(
                        ExecutionStep(
                            position=position,
                            key=step.id,
                            tool=step.tool,
                            params=redact(step.params),
                            title=str(redact(step.title)),
                            needs=step.needs,
                            risk=step.risk.value,
                            scope=step.scope,
                            scope_label=str(redact(step.scope_label)),
                            fingerprint=step.fingerprint,
                            decision=step.decision,
                            reason=step.reason,
                            rememberable=step.rememberable,
                            state=step.state.value,
                        )
                    )
            row.state, row.reply, row.finished_at = plan.state.value, plan.reply, plan.finished_at

    def record(self, plan: str, step: Step) -> None:
        """Store one attempt at a step, once it has ended."""
        with self.database.session() as session:
            stored = session.scalars(
                select(ExecutionStep).where(ExecutionStep.plan_id == plan, ExecutionStep.key == step.id)
            ).one()
            stored.state = step.state.value
            run = next((run for run in stored.runs if run.attempt == step.attempts), None)
            if run is None:
                run = ExecutionRun(
                    attempt=step.attempts,
                    state=step.state.value,
                    started_at=step.started_at or stamp(),
                )
                stored.runs.append(run)
            run.state, run.summary, run.error, run.hint = (
                step.state.value,
                step.summary,
                step.error,
                step.hint,
            )
            run.evidence = [item.model_dump(mode="json") for item in step.evidence]
            run.data, run.undoable, run.finished_at = step.data, step.undoable, step.finished_at

    def get(self, id: str) -> Plan | None:
        with self.database.session() as session:
            row = session.get(ExecutionPlan, id)
            return _plan(row) if row else None

    def of(self, conversation: str, limit: int = 6) -> list[Plan]:
        """What was done in this conversation, the newest first."""
        query = select(ExecutionPlan).where(ExecutionPlan.conversation_id == conversation)
        with self.database.session() as session:
            return [_plan(row) for row in session.scalars(query.order_by(ExecutionPlan.created_at.desc()).limit(limit))]

    def recent(self, limit: int = 50, before: str | None = None, state: str | None = None) -> list[Plan]:
        query = select(ExecutionPlan).order_by(ExecutionPlan.created_at.desc()).limit(limit)
        if before:
            query = query.where(ExecutionPlan.created_at < before)
        if state:
            query = query.where(ExecutionPlan.state == state)
        with self.database.session() as session:
            return [_plan(row) for row in session.scalars(query)]

    def interrupt_unfinished(self) -> int:
        """After a crash or a power cut: nothing is running, so say so."""
        unfinished = [PlanState.PLANNED.value, PlanState.WAITING.value, PlanState.RUNNING.value]
        with self.database.session() as session:
            rows = session.scalars(select(ExecutionPlan).where(ExecutionPlan.state.in_(unfinished))).all()
            for row in rows:
                row.state, row.finished_at = PlanState.INTERRUPTED.value, stamp()
                for step in row.steps:
                    if StepState(step.state) not in FINISHED:
                        step.state = StepState.CANCELLED.value
            return len(rows)


def _plan(row: ExecutionPlan) -> Plan:
    return Plan(
        id=row.id,
        conversation=row.conversation_id,
        request=row.request,
        language=Language(row.language),
        origin=Origin(channel=row.channel, by=row.read_by, automation=row.automation_id),
        state=PlanState(row.state),
        steps=[_step(step) for step in row.steps],
        unclear=[Unclear.model_validate(item) for item in row.unclear],
        reply=row.reply,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


def _step(row: ExecutionStep) -> Step:
    last = row.runs[-1] if row.runs else None
    return Step(
        id=row.key,
        tool=row.tool,
        params=row.params,
        title=row.title,
        needs=row.needs,
        risk=Risk(row.risk),
        scope=row.scope,
        scope_label=row.scope_label,
        fingerprint=row.fingerprint,
        decision=row.decision,
        reason=row.reason,
        rememberable=row.rememberable,
        state=StepState(row.state),
        attempts=len(row.runs),
        summary=last.summary if last else "",
        error=last.error if last else None,
        hint=last.hint if last else None,
        evidence=[Evidence.model_validate(item) for item in last.evidence] if last else [],
        data=last.data if last else {},
        undoable=last.undoable if last else False,
        started_at=last.started_at if last else None,
        finished_at=last.finished_at if last else None,
    )


class Projects(Repository):
    # Under this name the settings keep the folders of projects that were removed: NEXUS does not find them again.
    _LEFT_OUT = "projects.left_out"

    def save(self, project: Project) -> Project:
        """Add a project or refresh it. Entries the user edited keep their values."""
        with self.database.session() as session:
            self._leave_out(session, project.path, False)
            row = session.scalars(select(ProjectRow).where(ProjectRow.path == project.path)).one_or_none()
            if row is None:
                id = self._free_id(session, project.id)
                row = ProjectRow(id=id, path=project.path, registered_at=stamp())
                session.add(row)
            row.name, row.summary, row.stack, row.compose = (
                project.name,
                project.summary,
                list(project.stack),
                project.compose,
            )
            kept = {(entry.kind, entry.name): entry for entry in row.services if entry.edited}
            found = [
                ProjectService(
                    kind="task",
                    name=task.role,
                    title=task.title,
                    argv=list(task.argv),
                    folder=task.folder,
                    port=task.port,
                    source=task.source,
                )
                for task in project.tasks
            ] + [
                ProjectService(
                    kind="need",
                    name=need.service,
                    title="",
                    port=need.port,
                    source=need.source,
                    compose_service=need.compose_service,
                )
                for need in project.needs
            ]
            for entry in list(row.services):
                if not entry.edited:
                    row.services.remove(entry)
            session.flush()
            for entry in found:
                if (entry.kind, entry.name) not in kept:
                    row.services.append(entry)
            for position, entry in enumerate(row.services):
                entry.position = position
            session.flush()
            return _project(row)

    @staticmethod
    def _free_id(session: Session, wanted: str) -> str:
        """Two folders can share a name. The second becomes `api-2`."""
        id, number = wanted, 1
        while session.get(ProjectRow, id):
            number += 1
            id = f"{wanted}-{number}"
        return id

    def all(self) -> list[Project]:
        with self.database.session() as session:
            rows = session.scalars(select(ProjectRow).order_by(ProjectRow.used_at.desc().nulls_last(), ProjectRow.name))
            return [_project(row) for row in rows]

    def paths(self) -> tuple[str, ...]:
        """Only where they are, for whoever asks at every step."""
        with self.database.session() as session:
            return tuple(session.scalars(select(ProjectRow.path).order_by(ProjectRow.path)))

    def get(self, id: str) -> Project | None:
        with self.database.session() as session:
            row = session.get(ProjectRow, id)
            return _project(row) if row else None

    def edit_task(self, project: str, role: str, argv: Sequence[str], folder: str, port: int | None) -> Project | None:
        with self.database.session() as session:
            row = session.get(ProjectRow, project)
            if row is None:
                return None
            entry = next(
                (entry for entry in row.services if entry.kind == "task" and entry.name == role),
                None,
            )
            if entry is None:
                entry = ProjectService(kind="task", name=role, position=len(row.services))
                row.services.append(entry)
            entry.argv, entry.folder, entry.port, entry.edited = list(argv), folder, port, True
            entry.title, entry.source = " ".join(argv)[:160], "edited by you"
            session.flush()
            return _project(row)

    def touch(self, id: str, at: str | None = None) -> None:
        """It was used now, or at this moment. What was used later since then stays so."""
        at = at or stamp()
        older = ProjectRow.used_at.is_(None) | (ProjectRow.used_at < at)
        with self.database.session() as session:
            session.execute(update(ProjectRow).where(ProjectRow.id == id, older).values(used_at=at))

    def last_used(self) -> str | None:
        with self.database.session() as session:
            return session.scalar(
                select(ProjectRow.id)
                .where(ProjectRow.used_at.is_not(None))
                .order_by(ProjectRow.used_at.desc())
                .limit(1)
            )

    def remove(self, id: str) -> bool:
        with self.database.session() as session:
            row = session.get(ProjectRow, id)
            if row is None:
                return False
            self._leave_out(session, row.path, True)
            session.delete(row)
            return True

    def left_out(self) -> frozenset[str]:
        with self.database.session() as session:
            row = session.get(Setting, self._LEFT_OUT)
            return frozenset(row.value["paths"]) if row else frozenset()

    def _leave_out(self, session: Session, path: str, gone: bool) -> None:
        row = session.get(Setting, self._LEFT_OUT)
        paths = set(row.value["paths"]) if row else set()
        if (path in paths) != gone:
            paths ^= {path}
            session.merge(Setting(key=self._LEFT_OUT, value={"paths": sorted(paths)}))


def _project(row: ProjectRow) -> Project:
    return Project(
        id=row.id,
        name=row.name,
        path=row.path,
        summary=row.summary,
        stack=tuple(row.stack),
        compose=row.compose,
        tasks=tuple(
            Task(
                role=entry.name,
                title=entry.title,
                argv=tuple(entry.argv),
                folder=entry.folder,
                port=entry.port,
                source=entry.source,
            )
            for entry in row.services
            if entry.kind == "task"
        ),
        needs=tuple(
            Need(
                service=entry.name,
                port=entry.port,
                source=entry.source,
                compose_service=entry.compose_service,
            )
            for entry in row.services
            if entry.kind == "need"
        ),
    )


class Tools(Repository):
    def sync(self, known: Iterable[tuple[str, str, str]]) -> None:
        """Match the table to the tools in the code. A tool the user turned off stays off."""
        listed = {name: (risk, summary) for name, risk, summary in known}
        with self.database.session() as session:
            rows = {row.name: row for row in session.scalars(select(ToolRow))}
            for name, (risk, summary) in listed.items():
                row = rows.get(name)
                if row is None:
                    session.add(ToolRow(name=name, risk=risk, summary=summary, enabled=True))
                else:
                    row.risk, row.summary = risk, summary

    def disabled(self) -> set[str]:
        with self.database.session() as session:
            return set(session.scalars(select(ToolRow.name).where(ToolRow.enabled.is_(False))))

    def enable(self, name: str, enabled: bool) -> bool:
        with self.database.session() as session:
            return bool(changed(session.execute(update(ToolRow).where(ToolRow.name == name).values(enabled=enabled))))


class Metrics(Repository):
    def add(self, sample: dict[str, float | None]) -> None:
        with self.database.session() as session:
            session.merge(SystemMetric(at=stamp()[:16], **sample))

    def since(self, at: str) -> list[dict[str, Any]]:
        with self.database.session() as session:
            rows = session.scalars(select(SystemMetric).where(SystemMetric.at >= at).order_by(SystemMetric.at))
            return [
                {
                    "at": row.at,
                    "cpu": row.cpu,
                    "memory": row.memory,
                    "disk": row.disk,
                    "sent": row.sent,
                    "received": row.received,
                    "battery": row.battery,
                }
                for row in rows
            ]

    def prune(self, before: str) -> int:
        with self.database.session() as session:
            return int(changed(session.execute(delete(SystemMetric).where(SystemMetric.at < before))))


class Notifications(Repository):
    def add(
        self,
        kind: str,
        title: str,
        body: str = "",
        data: dict[str, Any] | None = None,
        due_at: str | None = None,
    ) -> dict[str, Any]:
        with self.database.session() as session:
            row = Notification(
                id=new_id("note"),
                kind=kind,
                title=title[:200],
                body=body,
                data=data or {},
                created_at=stamp(),
                due_at=due_at,
            )
            session.add(row)
            return _notification(row)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """What has already been shown. Reminders that are not due yet are left out."""
        with self.database.session() as session:
            rows = session.scalars(
                select(Notification)
                .where((Notification.due_at.is_(None)) | (Notification.due_at <= stamp()))
                .order_by(Notification.created_at.desc())
                .limit(limit)
            )
            return [_notification(row) for row in rows]

    def upcoming(self) -> list[dict[str, Any]]:
        with self.database.session() as session:
            rows = session.scalars(
                select(Notification)
                .where(Notification.due_at.is_not(None), Notification.read_at.is_(None))
                .order_by(Notification.due_at)
            )
            return [_notification(row) for row in rows]

    def read(self, id: str | None = None) -> int:
        query = update(Notification).where(Notification.read_at.is_(None)).values(read_at=stamp())
        query = (
            query.where(Notification.id == id)
            if id
            else query.where((Notification.due_at.is_(None)) | (Notification.due_at <= stamp()))
        )
        with self.database.session() as session:
            return int(changed(session.execute(query)))

    def remove(self, id: str) -> bool:
        with self.database.session() as session:
            return bool(changed(session.execute(delete(Notification).where(Notification.id == id))))


def _notification(row: Notification) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "body": row.body,
        "data": row.data,
        "created_at": row.created_at,
        "due_at": row.due_at,
        "read_at": row.read_at,
    }


class Phones(Repository):
    """The phones that may come to the door, and the number each one has counted to."""

    def add(self, name: str, key: str, permissions: list[str]) -> dict[str, Any]:
        with self.database.session() as session:
            row = Phone(
                id=new_id("phone"),
                name=name[:60],
                key=key,
                permissions=list(permissions),
                paired_at=stamp(),
                counter=0,
            )
            session.add(row)
            return _phone(row)

    def all(self) -> list[dict[str, Any]]:
        with self.database.session() as session:
            return [_phone(row) for row in session.scalars(select(Phone).order_by(Phone.paired_at))]

    def get(self, id: str) -> dict[str, Any] | None:
        with self.database.session() as session:
            row = session.get(Phone, id)
            return _phone(row) if row else None

    def count(self) -> int:
        with self.database.session() as session:
            return session.scalar(select(func.count()).select_from(Phone)) or 0

    def advance(self, id: str, counter: int, address: str) -> bool:
        """Count one message. False when its number does not go up, or when the phone is gone.

        One statement, so two copies of a message that arrive together cannot both count.
        """
        query = (
            update(Phone)
            .where(Phone.id == id, Phone.counter < counter)
            .values(counter=counter, seen_at=stamp(), address=address[:45])
        )
        with self.database.session() as session:
            return bool(changed(session.execute(query)))

    def allow(self, id: str, permissions: list[str]) -> bool:
        """Say anew what this phone may do."""
        with self.database.session() as session:
            row = session.get(Phone, id)
            if row is None:
                return False
            row.permissions = list(permissions)
            return True

    def remove(self, id: str) -> bool:
        with self.database.session() as session:
            return bool(changed(session.execute(delete(Phone).where(Phone.id == id))))

    def clear(self) -> int:
        with self.database.session() as session:
            return int(changed(session.execute(delete(Phone))))


def _phone(row: Phone) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "key": row.key,
        "permissions": list(row.permissions),
        "paired_at": row.paired_at,
        "seen_at": row.seen_at,
        "address": row.address,
        "counter": row.counter,
    }


class SettingsTable(Repository):
    def get(self, key: str) -> dict[str, Any] | None:
        with self.database.session() as session:
            row = session.get(Setting, key)
            return row.value if row else None

    def set(self, key: str, value: dict[str, Any]) -> None:
        with self.database.session() as session:
            session.merge(Setting(key=key, value=json.loads(json.dumps(value))))


def full_text(query: str) -> str:
    """User text as an FTS5 query: quoted words, joined by OR, with a prefix on the last one."""
    tokens = ["".join(char for char in word if char.isalnum() or char == "_") for word in query.split()]
    tokens = [token for token in tokens if token]
    if not tokens:
        return ""
    quoted = [f'"{token}"' for token in tokens]
    if len(tokens[-1]) > 2:
        quoted[-1] += "*"
    return " OR ".join(quoted)


def raw(session: Session, sql: str, **values: Any) -> Sequence[Any]:
    return session.execute(text(sql), values).all()
