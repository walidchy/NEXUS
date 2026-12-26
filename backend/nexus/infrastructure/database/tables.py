"""The schema. Migrations are generated from these classes and reviewed by hand."""

from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Fixed names keep migrations readable and let SQLite rebuild a table when it has to.
NAMES = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMES)
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON, list[str]: JSON}  # noqa: RUF012


# -- conversation -----------------------------------------------------------------------------


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(String(32), index=True)
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'nexus')", name="role"),
        Index(None, "conversation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(4), default="en")
    channel: Mapped[str] = mapped_column(String(12), default="typed")
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[str] = mapped_column(String(32))
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


# -- memory -----------------------------------------------------------------------------------


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint("importance BETWEEN 0 AND 1", name="importance"),
        CheckConstraint("type IN ('preference', 'fact', 'alias', 'project', 'episode', 'task')", name="type"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    type: Mapped[str] = mapped_column(String(12), index=True)
    content: Mapped[str] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(String(160), index=True)
    value: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(80))
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    pinned: Mapped[bool] = mapped_column(default=False)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[str] = mapped_column(String(32))
    accessed_at: Mapped[str] = mapped_column(String(32), index=True)
    accesses: Mapped[int] = mapped_column(default=0)
    entities: Mapped[list["MemoryEntity"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class MemoryEntity(Base):
    __tablename__ = "memory_entities"

    memory_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), primary_key=True)
    entity: Mapped[str] = mapped_column(String(120), primary_key=True, index=True)


# -- projects ---------------------------------------------------------------------------------


class ProjectRow(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    path: Mapped[str] = mapped_column(Text, unique=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    stack: Mapped[list[str]] = mapped_column(default=list)
    compose: Mapped[str | None] = mapped_column(Text)
    registered_at: Mapped[str] = mapped_column(String(32))
    used_at: Mapped[str | None] = mapped_column(String(32), index=True)
    services: Mapped[list["ProjectService"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ProjectService.position"
    )


class ProjectService(Base):
    """A part of a project that runs, or something outside it that it needs."""

    __tablename__ = "project_services"
    __table_args__ = (
        UniqueConstraint("project_id", "kind", "name"),
        CheckConstraint("kind IN ('task', 'need')", name="kind"),
        CheckConstraint("port IS NULL OR port BETWEEN 1 AND 65535", name="port"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(default=0)
    kind: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160), default="")
    argv: Mapped[list[str]] = mapped_column(default=list)
    folder: Mapped[str] = mapped_column(Text, default="")
    port: Mapped[int | None]
    # The entry in the project's compose file, for a service that runs there.
    compose_service: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(Text, default="")
    # Set when the user edited the entry, so a new scan leaves it alone.
    edited: Mapped[bool] = mapped_column(default=False)


# -- tools and plans --------------------------------------------------------------------------


class ToolRow(Base):
    __tablename__ = "tools"

    name: Mapped[str] = mapped_column(String(60), primary_key=True)
    risk: Mapped[str] = mapped_column(String(12))
    summary: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)


class ExecutionPlan(Base):
    __tablename__ = "execution_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    request: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(4))
    channel: Mapped[str] = mapped_column(String(12))
    read_by: Mapped[str] = mapped_column(String(12))
    automation_id: Mapped[str | None] = mapped_column(String(32), index=True)
    state: Mapped[str] = mapped_column(String(12), index=True)
    reply: Mapped[str] = mapped_column(Text, default="")
    unclear: Mapped[list[Any]] = mapped_column(default=list)
    created_at: Mapped[str] = mapped_column(String(32), index=True)
    finished_at: Mapped[str | None] = mapped_column(String(32))
    steps: Mapped[list["ExecutionStep"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ExecutionStep.position"
    )


class ExecutionStep(Base):
    __tablename__ = "execution_steps"
    __table_args__ = (UniqueConstraint("plan_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("execution_plans.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    key: Mapped[str] = mapped_column(String(16))
    tool: Mapped[str] = mapped_column(ForeignKey("tools.name"), index=True)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    title: Mapped[str] = mapped_column(Text)
    needs: Mapped[list[str]] = mapped_column(default=list)
    risk: Mapped[str] = mapped_column(String(12))
    scope: Mapped[str] = mapped_column(Text)
    scope_label: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(Text, default="")
    rememberable: Mapped[bool] = mapped_column(default=False)
    state: Mapped[str] = mapped_column(String(12))
    runs: Mapped[list["ExecutionRun"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ExecutionRun.attempt"
    )


class ExecutionRun(Base):
    """One attempt at one step. A retry adds a row, so failures stay visible."""

    __tablename__ = "execution_runs"
    __table_args__ = (UniqueConstraint("step_id", "attempt"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    step_id: Mapped[int] = mapped_column(ForeignKey("execution_steps.id", ondelete="CASCADE"), index=True)
    attempt: Mapped[int]
    state: Mapped[str] = mapped_column(String(12))
    summary: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    hint: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[list[Any]] = mapped_column(default=list)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    undoable: Mapped[bool] = mapped_column(default=False)
    started_at: Mapped[str] = mapped_column(String(32))
    finished_at: Mapped[str | None] = mapped_column(String(32))


# -- security ---------------------------------------------------------------------------------


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("tool", "scope"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    tool: Mapped[str] = mapped_column(String(60))
    scope: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[str | None] = mapped_column(String(32), index=True)
    used_at: Mapped[str | None] = mapped_column(String(32))
    uses: Mapped[int] = mapped_column(default=0)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    at: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    # Plain columns: deleting a conversation must not touch what the log says happened.
    plan_id: Mapped[str | None] = mapped_column(String(32), index=True)
    step: Mapped[str | None] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    previous: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64), unique=True)


# -- automation -------------------------------------------------------------------------------


class Automation(Base):
    __tablename__ = "automations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(default=False, index=True)
    # Digests of the steps the user approved when enabling it.
    approved: Mapped[list[str]] = mapped_column(default=list)
    created_at: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(String(32))
    nodes: Mapped[list["AutomationNode"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="AutomationNode.position"
    )


class AutomationNode(Base):
    __tablename__ = "automation_nodes"
    __table_args__ = (
        UniqueConstraint("automation_id", "key"),
        CheckConstraint("kind IN ('trigger', 'command', 'condition', 'briefing', 'notify')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    automation_id: Mapped[str] = mapped_column(ForeignKey("automations.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    key: Mapped[str] = mapped_column(String(24))
    kind: Mapped[str] = mapped_column(String(12))
    label: Mapped[str] = mapped_column(String(160), default="")
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Keys of the nodes this one follows: "check" or, after a condition, "check:yes".
    after: Mapped[list[str]] = mapped_column(default=list)
    x: Mapped[float] = mapped_column(Float, default=0)
    y: Mapped[float] = mapped_column(Float, default=0)


class AutomationRun(Base):
    __tablename__ = "automation_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    automation_id: Mapped[str] = mapped_column(ForeignKey("automations.id", ondelete="CASCADE"), index=True)
    cause: Mapped[str] = mapped_column(String(160))
    state: Mapped[str] = mapped_column(String(12), index=True)
    nodes: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[str] = mapped_column(String(32), index=True)
    finished_at: Mapped[str | None] = mapped_column(String(32))


# -- knowledge --------------------------------------------------------------------------------


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    root: Mapped[str] = mapped_column(Text, index=True)
    path: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(12))
    size: Mapped[int]
    modified: Mapped[float] = mapped_column(Float)
    digest: Mapped[str] = mapped_column(String(64), index=True)
    duplicate_of: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    indexed_at: Mapped[str] = mapped_column(String(32))


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    page: Mapped[int | None]
    first_line: Mapped[int]
    last_line: Mapped[int]
    heading: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)


# -- machine and application ------------------------------------------------------------------


class SystemMetric(Base):
    """One row per minute. Older rows are removed after the retention period."""

    __tablename__ = "system_metrics"

    at: Mapped[str] = mapped_column(String(32), primary_key=True)
    cpu: Mapped[float]
    memory: Mapped[float]
    disk: Mapped[float]
    sent: Mapped[float]
    received: Mapped[float]
    battery: Mapped[float | None]


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[str] = mapped_column(String(32), index=True)
    due_at: Mapped[str | None] = mapped_column(String(32), index=True)
    read_at: Mapped[str | None] = mapped_column(String(32))


class Phone(Base):
    """A phone that was paired at the desk. Its key is the public half: nothing here lets anyone sign as it."""

    __tablename__ = "phones"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(120), unique=True)
    permissions: Mapped[list[str]] = mapped_column(default=list)
    paired_at: Mapped[str] = mapped_column(String(32))
    seen_at: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(45))
    # The number of the last message that counted. A message with this number or a lower one is a copy.
    counter: Mapped[int] = mapped_column(BigInteger, default=0)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(default=dict)
