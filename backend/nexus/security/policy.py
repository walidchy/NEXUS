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

# “Task” is a yes to this step and to the same kind of change in the same folder, until the task ends.
Choice = Literal["once", "task", "hour", "always", "refuse"]


class Scope(BaseModel):
    """What a step touches: `key` for comparison, `label` for people."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    # Set when this place is off limits whatever the user answers.
    forbidden: str | None = None
    # A change outside the user's own folders. It is shown first, unless the user gave full access.
    outside: bool = False
    # The folder it stays in, for a yes that holds for a whole task: the project, or the folder of the file.
    within: str = ""


class Decision(BaseModel):
    kind: Literal["allow", "ask", "deny"]
    reason: str
    # Whether a lasting permission may be offered for this step.
    rememberable: bool = False


class Approval(BaseModel):
    choice: Choice
    fingerprint: str
    channel: Literal["screen", "voice", "phone"] = "screen"
    # The phone it came from, and its name.
    phone: str = ""
    device: str = ""
    # It was said into that phone, and nobody touched it.
    aloud: bool = False


class Mismatch(Exception):
    """An approval that does not fit the step it was given for."""


class NeedsAHand(Mismatch):
    """A yes that was only said, for a step that a finger or a mouse has to allow."""


class AtTheDesk(Mismatch):
    """A yes from a phone, for a step that only the computer itself can allow."""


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
        asked_for: bool = False,
        caution: str | None = None,
    ) -> Decision:
        """`caution` is a reason to show this step first even though it would otherwise just run. `asked_for` says that
        the user's own words asked for exactly this step, at the computer."""
        if scope.forbidden:
            # The scope knows why, in words for the user. Without it, the risk alone says never.
            return Decision(kind="deny", reason=scope.forbidden)
        if risk is Risk.PROHIBITED:
            return Decision(kind="deny", reason="NEXUS never does this")
        if not enabled:
            return Decision(kind="deny", reason="You turned this tool off")
        if caution:
            return Decision(kind="ask", reason=caution)
        if risk is Risk.READ_ONLY:
            return Decision(kind="allow", reason="Reads only")
        trust = self._trust()
        if trust == "read":
            return Decision(kind="deny", reason="NEXUS is set to look only, so it changes nothing")
        automated = origin.channel == "automation"
        if risk is Risk.DESTRUCTIVE or (scope.outside and (trust != "full" or automated)):
            if automated and approved_ahead and trust == "full":
                return Decision(kind="allow", reason="Approved with the automation")
            if asked_for and trust == "full" and not automated and not scope.outside:
                return Decision(kind="allow", reason="You asked for exactly this")
            return Decision(
                kind="ask", reason="Cannot be undone" if risk is Risk.DESTRUCTIVE else "Outside your own folders"
            )
        if automated:
            if approved_ahead:
                return Decision(kind="allow", reason="Approved with the automation")
            return Decision(kind="ask", reason="Changed since the automation was approved")
        if trust == "full":
            return Decision(kind="allow", reason="You gave NEXUS full access")
        if instant and risk is Risk.LOW:
            # Opening, launching, searching, volume and the like: what NEXUS is for. They just run, whether the rules
            # read the request or a model did.
            return Decision(kind="allow", reason="An everyday action")
        if origin.by == "model":
            # A stored permission covers what the user says, not what a model proposes.
            return Decision(kind="ask", reason="Proposed by the language model")
        if self._valid(tool, scope.key):
            return Decision(kind="allow", reason="You allowed this", rememberable=True)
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
        """Check an answer against its step. Returns whether the step may run. `scope.within` is set when a yes for the
        whole task was offered with it."""
        if approval.choice == "refuse":
            return False
        if approval.fingerprint != expected:
            raise Mismatch("The step changed after you saw it. Review it again.")
        said = approval.channel == "voice" and self._trust() == "ask"
        if (said or approval.aloud) and risk is not Risk.LOW:
            # Any sound in the room can say yes. Changes need a hand on the keyboard, unless the user chose otherwise,
            # and what a phone allows always needs a touch.
            raise NeedsAHand("Confirm this one on screen.")
        if approval.choice != "once":
            offered = bool(scope.within) if approval.choice == "task" else rememberable
            if not offered or risk is Risk.DESTRUCTIVE:
                raise Mismatch("This step has to be confirmed every time.")
        if approval.choice in {"hour", "always"}:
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
