import json
from itertools import pairwise

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from nexus.infrastructure.database import Database
from nexus.security import AuditTrail


def filled(count: int = 6) -> tuple[Database, AuditTrail]:
    database = Database()
    trail = AuditTrail(database)
    for number in range(count):
        trail.write("step.done", {"number": number, "command": "token=abcdef123456"}, plan="p1")
    return database, trail


def test_an_untouched_log_is_intact() -> None:
    _, trail = filled()
    verdict = trail.verify()
    assert verdict.intact
    assert verdict.entries == 6


def test_secrets_never_reach_the_log() -> None:
    _, trail = filled()
    assert "abcdef123456" not in "".join(trail.export())


@pytest.mark.parametrize("statement", ["UPDATE audit_logs SET body = '{}'", "DELETE FROM audit_logs"])
def test_the_database_refuses_to_change_it(statement: str) -> None:
    database, _ = filled()
    with pytest.raises(DatabaseError, match="append-only"), database.session() as session:
        session.execute(text(statement))


@given(row=st.integers(1, 6), column=st.sampled_from(["body", "at", "kind", "plan_id", "digest", "previous"]))
@settings(max_examples=25, deadline=None)
def test_any_edit_shows_even_without_the_triggers(row: int, column: str) -> None:
    database, trail = filled()
    with database.session() as session:
        session.execute(text("DROP TRIGGER audit_logs_no_update"))
        session.execute(text(f"UPDATE audit_logs SET {column} = 'changed' WHERE seq = :row"), {"row": row})
    verdict = trail.verify()
    assert not verdict.intact
    assert verdict.broken_at in {row, row + 1}


def test_a_removed_entry_shows() -> None:
    database, trail = filled()
    with database.session() as session:
        session.execute(text("DROP TRIGGER audit_logs_no_delete"))
        session.execute(text("DELETE FROM audit_logs WHERE seq = 3"))
    assert trail.verify().reason == "An entry is missing."


def test_the_export_can_be_checked_by_someone_else() -> None:
    _, trail = filled()
    rows = [json.loads(line) for line in trail.export()]
    assert [row["seq"] for row in rows] == [1, 2, 3, 4, 5, 6]
    assert all(after["previous"] == before["digest"] for before, after in pairwise(rows))


def test_reading_goes_backwards_in_pages() -> None:
    _, trail = filled()
    first = trail.read(limit=2)
    assert [entry.seq for entry in first] == [6, 5]
    assert [entry.seq for entry in trail.read(limit=2, before=5)] == [4, 3]
    assert trail.read(plan="other") == []
