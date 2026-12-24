"""An append-only record. Each entry carries the digest of the one before it, so any edit shows."""

import hashlib
import json
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select

from nexus.domain.clock import stamp
from nexus.infrastructure.database.engine import Database
from nexus.infrastructure.database.tables import AuditLog
from nexus.security.redaction import redact

START = "0" * 64


class Entry(BaseModel):
    seq: int
    at: str
    kind: str
    plan: str | None
    step: str | None
    body: dict[str, Any]
    previous: str
    digest: str


class Verdict(BaseModel):
    intact: bool
    entries: int
    head: str
    broken_at: int | None = None
    reason: str | None = None


def seal(seq: int, at: str, kind: str, plan: str | None, step: str | None, body: str, previous: str) -> str:
    content = json.dumps([seq, at, kind, plan, step, body, previous], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


class AuditTrail:
    def __init__(self, database: Database) -> None:
        self._database = database

    def write(self, kind: str, body: dict[str, Any], plan: str | None = None, step: str | None = None) -> Entry:
        text = json.dumps(redact(body), ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        with self._database.session() as session:
            last = session.scalars(select(AuditLog).order_by(AuditLog.seq.desc()).limit(1)).one_or_none()
            seq, previous, at = (
                (last.seq + 1 if last else 1),
                (last.digest if last else START),
                stamp(),
            )
            row = AuditLog(
                seq=seq,
                at=at,
                kind=kind,
                plan_id=plan,
                step=step,
                body=text,
                previous=previous,
                digest=seal(seq, at, kind, plan, step, text, previous),
            )
            session.add(row)
            return _entry(row)

    def read(
        self,
        limit: int = 100,
        before: int | None = None,
        plan: str | None = None,
        kind: str | None = None,
        since: str | None = None,
    ) -> list[Entry]:
        query = select(AuditLog).order_by(AuditLog.seq.desc()).limit(limit)
        if before:
            query = query.where(AuditLog.seq < before)
        if plan:
            query = query.where(AuditLog.plan_id == plan)
        if kind:
            query = query.where(AuditLog.kind.startswith(kind))
        if since:
            query = query.where(AuditLog.at >= since)
        with self._database.session() as session:
            return [_entry(row) for row in session.scalars(query)]

    def count(self) -> int:
        with self._database.session() as session:
            return session.scalar(select(func.count()).select_from(AuditLog)) or 0

    def export(self) -> Iterator[str]:
        """The whole log as JSON lines, oldest first, digests included."""
        with self._database.session() as session:
            for row in session.scalars(select(AuditLog).order_by(AuditLog.seq)).yield_per(500):
                yield _entry(row).model_dump_json() + "\n"

    def verify(self) -> Verdict:
        previous, expected = START, 1
        with self._database.session() as session:
            for row in session.scalars(select(AuditLog).order_by(AuditLog.seq)).yield_per(500):
                reason = None
                if row.seq != expected:
                    reason = "An entry is missing."
                elif row.previous != previous:
                    reason = "This entry does not follow the one before it."
                elif row.digest != seal(row.seq, row.at, row.kind, row.plan_id, row.step, row.body, row.previous):
                    reason = "This entry was changed after it was written."
                if reason:
                    return Verdict(
                        intact=False,
                        entries=expected - 1,
                        head=previous,
                        broken_at=row.seq,
                        reason=reason,
                    )
                previous, expected = row.digest, expected + 1
        return Verdict(intact=True, entries=expected - 1, head=previous)


def _entry(row: AuditLog) -> Entry:
    return Entry(
        seq=row.seq,
        at=row.at,
        kind=row.kind,
        plan=row.plan_id,
        step=row.step,
        body=json.loads(row.body),
        previous=row.previous,
        digest=row.digest,
    )
