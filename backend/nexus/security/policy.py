"""The rules that decide whether a step runs, asks or is refused.

A permission is tied to the exact step that was shown. The fingerprint covers the tool, its
parameters and what it touches, and it is computed again right before the step runs. If anything
changed in between, the permission no longer applies.
"""

import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select

from nexus.domain.clock import new_id, now, stamp
from nexus.domain.plan import Origin, Risk, Trust
from nexus.infrastructure.database.engine import Database, changed
from nexus.infrastructure.database.tables import Permission

Choice = Literal["once", "hour", "always", "refuse"]


class Scope(BaseModel):
    """What a step touches: `key` for comparison, `label` for people."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    # Set when this place is off limits whatever the user answers.
    forbidden: str | None = None


class Decision(BaseModel):
    kind: Literal["allow", "ask", "deny"]
    reason: str
    # Whether a lasting permission may be offered for this step.
    rememberable: bool = False


class Approval(BaseModel):
    choice: Choice
    fingerprint: str
    channel: Literal["screen", "voice"] = "screen"


class Mismatch(Exception):
    """An approval that does not fit the step it was given for."""


def fingerprint(tool: str, params: dict[str, Any], scope: str, plan: str = "", step: str = "") -> str:
    """Without a plan and a step, the digest identifies the action itself, for automations."""
    content = json.dumps([plan, step, tool, params, scope], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(content.encode()).hexdigest()


class Policy:
    """The order of the rules is the order of their weight: what is never done comes before what the user chose."""

    def __init__(self, database: Database, trust: Callable[[], Trust] = lambda: "ask") -> None:
        self._database = database
        # Read each time: the choice can change while NEXUS runs.
        self._trust = trust

    def decide(
        self,
        tool: str,
        risk: Risk,
        scope: Scope,
        origin: Origin,
        *,
        enabled: bool = True,
        approved_ahead: bool = False,
        instant: bool = False,
    ) -> Decision:
        if risk is Risk.PROHIBITED:
            return Decision(kind="deny", reason="NEXUS never does this")
        if scope.forbidden:
            return Decision(kind="deny", reason=scope.forbidden)
        if not enabled:
            return Decision(kind="deny", reason="You turned this tool off")
        if risk is Risk.READ_ONLY:
            return Decision(kind="allow", reason="Reads only")
        trust = self._trust()
        automated = origin.channel == "automation"
        if origin.channel == "voice" and not origin.addressed and risk is not Risk.LOW:
            # A voice in the room is not proof of who spoke, or to whom. No choice of the user covers this.
            return Decision(kind="ask", reason="Heard in the room, and not said to NEXUS by its name")
        if risk is Risk.DESTRUCTIVE:
            if trust == "full" and origin.by == "grammar" and (approved_ahead or not automated):
                return Decision(kind="allow", reason="You let NEXUS act without asking")
            return Decision(kind="ask", reason="Cannot be undone")
        if automated:
            if approved_ahead:
                return Decision(kind="allow", reason="Approved with the automation")
            return Decision(kind="ask", reason="Changed since the automation was approved")
        if origin.by == "model":
            # A stored permission covers what the user says, not what a model proposes.
            if trust == "full" or (trust == "trusted" and risk is Risk.LOW):
                return Decision(kind="allow", reason="You let NEXUS act on what it understands")
            return Decision(kind="ask", reason="Proposed by the language model")
        if instant and risk is Risk.LOW:
            # Opening, launching, searching, volume and the like: what NEXUS is for. They just run.
            return Decision(kind="allow", reason="An everyday action")
        if self._valid(tool, scope.key):
            return Decision(kind="allow", reason="You allowed this", rememberable=True)
        if trust != "ask":
            return Decision(kind="allow", reason="You let NEXUS act on what you ask")
        reason = "Opens, starts or stops something" if risk is Risk.LOW else "Changes something"
        return Decision(kind="ask", reason=reason, rememberable=True)

    def accept(
        self,
        approval: Approval,
        expected: str,
        tool: str,
        risk: Risk,
        scope: Scope,
        *,
        rememberable: bool,
    ) -> bool:
        """Check an answer against its step. Returns whether the step may run."""
        if approval.choice == "refuse":
            return False
        if approval.fingerprint != expected:
            raise Mismatch("The step changed after you saw it. Review it again.")
        if approval.channel == "voice" and risk is not Risk.LOW and self._trust() == "ask":
            # Any sound in the room can say yes. Changes need a hand on the keyboard, unless the user chose otherwise.
            raise Mismatch("Confirm this one on screen.")
        if approval.choice != "once":
            if not rememberable or risk is Risk.DESTRUCTIVE:
                raise Mismatch("This step has to be confirmed every time.")
            self._grant(tool, scope, None if approval.choice == "always" else timedelta(hours=1))
        return True

    def _grant(self, tool: str, scope: Scope, lifetime: timedelta | None) -> None:
        expires = stamp(now() + lifetime) if lifetime else None
        with self._database.session() as session:
            row = session.scalars(
                select(Permission).where(Permission.tool == tool, Permission.scope == scope.key)
            ).one_or_none()
            if row is None:
                row = Permission(id=new_id("perm"), tool=tool, scope=scope.key, label=scope.label, uses=0)
                session.add(row)
            row.created_at, row.expires_at, row.label = stamp(), expires, scope.label

    def _valid(self, tool: str, scope: str) -> bool:
        with self._database.session() as session:
            row = session.scalars(
                select(Permission).where(Permission.tool == tool, Permission.scope == scope)
            ).one_or_none()
            return row is not None and (row.expires_at is None or row.expires_at > stamp())

    def used(self, tool: str, scope: str) -> None:
        with self._database.session() as session:
            row = session.scalars(
                select(Permission).where(Permission.tool == tool, Permission.scope == scope)
            ).one_or_none()
            if row:
                row.uses, row.used_at = row.uses + 1, stamp()

    def granted(self) -> list[dict[str, Any]]:
        """Permissions that still apply. Expired ones are removed on the way."""
        with self._database.session() as session:
            session.execute(
                delete(Permission).where(Permission.expires_at.is_not(None), Permission.expires_at <= stamp())
            )
            rows = session.scalars(select(Permission).order_by(Permission.created_at.desc()))
            return [
                {
                    "id": row.id,
                    "tool": row.tool,
                    "scope": row.scope,
                    "label": row.label,
                    "created_at": row.created_at,
                    "expires_at": row.expires_at,
                    "used_at": row.used_at,
                    "uses": row.uses,
                }
                for row in rows
            ]

    def revoke(self, id: str | None = None) -> int:
        query = delete(Permission).where(Permission.id == id) if id else delete(Permission)
        with self._database.session() as session:
            return int(changed(session.execute(query)))
