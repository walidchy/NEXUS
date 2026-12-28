import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from nexus.domain.clock import now
from nexus.infrastructure.database import Database, RestoreError
from nexus.infrastructure.database.repositories import Conversations, SettingsTable, full_text, raw
from nexus.infrastructure.database.tables import Base
from nexus.settings import Alerts, Paths, SettingsStore

SPECIFIED = {
    "conversations", "messages", "memories", "projects", "project_services", "tools", "execution_plans", "execution_steps", "execution_runs",
    "permissions", "audit_logs", "automations", "automation_nodes", "automation_runs", "documents", "document_chunks", "system_metrics",
    "notifications", "settings",
}  # fmt: skip


@pytest.fixture
def database(tmp_path: Path) -> Database:
    return Database(tmp_path / "nexus.sqlite3")


def test_every_table_of_the_specification_exists(database: Database) -> None:
    assert set(inspect(database.engine).get_table_names()) >= SPECIFIED


def test_the_migrations_lead_to_the_tables_in_the_code(database: Database) -> None:
    def ours(_: object, name: str | None, kind: str, __: bool, ___: object) -> bool:
        return not (kind == "table" and name is not None and "_search" in name)

    with database.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_object": ours})
        assert compare_metadata(context, Base.metadata) == []


def test_down_and_up_again(database: Database) -> None:
    with database.engine.begin() as connection:
        command.downgrade(database.config(connection), "base")
    assert set(inspect(database.engine).get_table_names()) == {"alembic_version"}
    database.migrate()
    assert database.revision() == database.head()


def test_an_update_makes_a_backup_first(tmp_path: Path) -> None:
    path = tmp_path / "nexus.sqlite3"
    Database(path).close()
    with sqlite3.connect(path) as raw_connection:
        raw_connection.execute("UPDATE alembic_version SET version_num = '9999'")
    with pytest.raises(RuntimeError, match="newer version"):
        Database(path)


def test_settings_of_another_version_keep_what_still_makes_sense(database: Database) -> None:
    table = SettingsTable(database)
    table.set(
        "settings",
        {
            "voice": {"speed": 1.2, "speaker": "a voice that was removed", "an_old_switch": True},
            "project_roots": ["/code", 7, "/work", None],
            "a_future_section": {"anything": 1},
            "alerts": "not a section any more",
            "editor": "code",
        },
    )
    found = SettingsStore(table).current
    assert (found.voice.speed, found.voice.speaker) == (1.2, "george")
    assert found.project_roots == ["/code", "/work"]
    assert found.alerts == Alerts()
    assert found.editor == "code"


def test_the_knobs_of_an_older_version_are_let_go_and_the_choices_are_kept(database: Database) -> None:
    """Until 0.5 a sensitivity, limits for alerts and days of readings were saved with every other setting. They
    are no settings any more: NEXUS decides them. What the user chose is still there."""
    table = SettingsTable(database)
    table.set(
        "settings",
        {
            "voice": {
                "microphone": True, "wake_word": True, "speaker": "nova", "wake_sensitivity": 0.9,
                "wake_cooldown": 2.0, "clap_sensitivity": 0.5, "wake_view": "full", "greeting": False,
            },
            "interface": {"preset": "high", "motion": "full", "name": "Walid", "reply_in": "fr"},
            "alerts": {"enabled": False, "cpu": 50, "memory": 92, "disk": 95, "battery": 15, "hold_seconds": 5},
            "retention": {"metrics_days": 30, "conversations_days": 90, "memories_days": 0},
            "trust": "full",
            "trust_chosen": True,
        },
    )  # fmt: skip
    found = SettingsStore(table).current
    assert (found.voice.microphone, found.voice.wake_word, found.voice.speaker) == (True, True, "nova")
    assert (found.voice.greeting, found.interface.name, found.interface.reply_in) == (False, "Walid", "fr")
    assert (found.alerts.enabled, found.retention.conversations_days, found.trust) == (False, 90, "full")
    assert set(found.voice.model_dump()) == {
        "microphone", "speak", "wake_word", "phrases", "claps", "greeting", "chime", "device", "speed", "volume", "hears",
        "speaker", "shows",
    }  # fmt: skip


def test_keeping_every_conversation_was_not_a_choice_before_it_could_be_made(database: Database) -> None:
    """Until 0.5 a new installation held 0 days, nothing was ever deleted, and every setting was saved with the
    others. From 0.6 on, 0 is what somebody chose in Settings."""
    table = SettingsTable(database)
    table.set("settings", {"retention": {"metrics_days": 7, "conversations_days": 0, "memories_days": 180}})
    assert SettingsStore(table).current.retention.conversations_days == 30
    table.set("settings", {"retention": {"conversations_days": 0}})
    assert SettingsStore(table).current.retention.conversations_days == 0


def test_conversations_are_let_go_by_their_last_word(database: Database) -> None:
    chats = Conversations(database)
    old, new = chats.open(title="last week"), chats.open(title="today")
    chats.add(old, "user", "open the shop")
    chats.add(new, "user", "how much RAM is free?")
    with database.session() as session:
        session.execute(
            text("UPDATE conversations SET updated_at = '2026-01-01T08:00:00.000+00:00' WHERE id = :id"), {"id": old}
        )
    assert chats.clear(before="2026-06-01T00:00:00.000+00:00") == 1, "only what was not written to since"
    assert [row["id"] for row in chats.recent()] == [new]
    assert chats.clear(keep=[new]) == 0, "a conversation with a plan at work stays"
    assert chats.clear() == 1
    assert chats.recent() == [] and chats.messages(new) == [], "its messages go with it"


def test_what_nexus_noted_by_itself_leaves_the_memory_with_the_update(tmp_path: Path) -> None:
    """Until 0.5 every plan left a line in the memory. Only what the user asked for, or pinned, is kept."""
    path = tmp_path / "nexus.sqlite3"
    database = Database(path)
    with database.engine.begin() as connection:
        command.downgrade(database.config(connection), "0002")
        for id, type, pinned in (("m1", "episode", 0), ("m2", "episode", 1), ("m3", "fact", 0)):
            connection.execute(
                text(
                    "INSERT INTO memories (id, type, content, source, importance, pinned, created_at, accessed_at, "
                    "accesses) VALUES (:id, :type, 'open Spotify → completed', 'plan_1', 0.3, :pinned, 'now', 'now', 0)"
                ),
                {"id": id, "type": type, "pinned": pinned},
            )
        connection.execute(text("INSERT INTO memory_entities (memory_id, entity) VALUES ('m1', 'spotify')"))
    database.close()
    updated = Database(path)
    with updated.engine.connect() as connection:
        assert [row[0] for row in connection.execute(text("SELECT id FROM memories ORDER BY id"))] == ["m2", "m3"]
        assert connection.execute(text("SELECT count(*) FROM memory_entities")).scalar() == 0
    updated.close()


def test_the_three_phrases_of_an_older_version_were_not_a_choice(database: Database) -> None:
    """0.3 listened for three phrases and saved them with every other setting, as it saved “keep listening”.

    Three others are listened for now, and a conversation ends by itself. Who chose their own phrases keeps them.
    """
    table = SettingsTable(database)
    saved = {"microphone": True, "phrases": ["hey_jarvis", "wake_up_jarvis", "hey_nexus"], "keep_listening": True}
    table.set("settings", {"voice": {**saved, "follow_up_seconds": 60}, "trust": "trusted", "trust_chosen": True})
    found = SettingsStore(table).current
    assert (found.voice.phrases, found.voice.microphone, found.trust) == (
        ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis"),
        True,
        "full",
    )
    assert "keep_listening" not in found.voice.model_dump()
    table.set("settings", {"voice": {"phrases": ["hey_nexus", "hey_jarvis"]}})
    assert SettingsStore(table).current.voice.phrases == ("hey_nexus", "hey_jarvis")


def test_who_said_yes_to_hands_free_can_clap_and_say_wake_up_after_the_update(database: Database) -> None:
    """0.4 to 0.6 heard “Hey Jarvis” alone, and the claps were a switch nobody was told about.

    It is done once. A choice that is made afterwards stays, and a microphone that was not open does not open.
    """
    table = SettingsTable(database)
    table.set("settings", {"voice": {"microphone": True, "wake_word": True, "phrases": ["hey_jarvis"], "claps": False}})
    store = SettingsStore(table)
    usual = ("hey_jarvis", "wake_up_jarvis", "fi9_jarvis")
    assert (store.current.voice.phrases, store.current.voice.claps) == (usual, True)
    store.update({"voice": {"claps": False, "phrases": ["hey_jarvis"]}})
    again = SettingsStore(table).current.voice
    assert (again.phrases, again.claps) == (("hey_jarvis",), False)
    table.set("settings", {"voice": {"microphone": True, "wake_word": False, "claps": False}})
    assert not SettingsStore(table).current.voice.claps, "the microphone was only for the button"


@pytest.mark.parametrize(
    ("saved", "chosen"),
    [
        ({"editor": "code"}, False),  # from 0.1: never asked
        ({"trust": "ask", "editor": "code"}, False),  # from 0.2.0, which wrote the default down with everything else
        ({"trust": "trusted"}, True),  # from 0.2.0: nobody gets there without choosing it
        ({"trust": "full"}, True),
        ({"trust": "ask", "trust_chosen": True}, True),  # chose to be asked, and is not offered it again
    ],
)
def test_who_never_chose_what_nexus_may_do_unasked_is_known(database: Database, saved: dict, chosen: bool) -> None:
    """The choice is offered once, where NEXUS asks. An update from a version that never offered it must not hide it."""
    table = SettingsTable(database)
    table.set("settings", saved)
    store = SettingsStore(table)
    assert store.current.trust_chosen is chosen
    # "trusted" and "full" are one level since 0.5, and it asks before what cannot be undone: the old
    # "trusted" keeps what it had, and the old "full" is asked a little more than before.
    expected = "full" if saved.get("trust") == "trusted" else saved.get("trust", "ask")
    assert store.current.trust == expected, "and nothing is widened by reading it"


def test_the_data_is_not_in_the_folder_of_the_program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEXUS_HOME", raising=False)
    paths = Paths()
    assert paths.models.parent == paths.logs.parent == paths.database.parent == paths.data
    # The installer puts the program in %LOCALAPPDATA%\\NEXUS and replaces what is in there.
    assert paths.data.name != "NEXUS" or os.name != "nt"


def test_rows_that_make_no_sense_are_refused(database: Database) -> None:
    with pytest.raises(IntegrityError), database.session() as session:
        session.execute(
            text(
                "INSERT INTO messages (id, conversation_id, role, text, language, channel, data, created_at) VALUES ('m', 'ghost', 'user', '', 'en', 'typed', '{}', '')"
            )
        )
    with pytest.raises(IntegrityError), database.session() as session:
        session.execute(
            text(
                "INSERT INTO memories (id, type, content, source, importance, pinned, created_at, accessed_at, accesses) VALUES ('m', 'fact', '', '', 7, 0, '', '', 0)"
            )
        )


def test_removing_a_conversation_removes_its_messages(database: Database) -> None:
    chats = Conversations(database)
    chat = chats.open(title="x")
    chats.add(chat, "user", "hello")
    assert chats.remove(chat)
    assert chats.messages(chat) == []


def test_a_failed_transaction_leaves_nothing(database: Database) -> None:
    chats = Conversations(database)

    def failing() -> None:
        with database.session() as session:
            session.execute(text("INSERT INTO settings (key, value) VALUES ('a', '{}')"))
            raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        failing()
    with database.session() as session:
        assert raw(session, "SELECT * FROM settings") == []
    assert chats.recent() == []


def test_backup_and_restore(database: Database) -> None:
    chats = Conversations(database)
    chat = chats.open(title="kept")
    chats.add(chat, "user", "before")
    saved = database.backup()
    chats.add(chat, "user", "after")
    safety = database.restore(saved.name)
    assert [message["text"] for message in chats.messages(chat)] == ["before"]
    database.restore(safety.name)
    assert [message["text"] for message in chats.messages(chat)] == ["before", "after"]


def test_only_a_healthy_backup_is_restored(database: Database, tmp_path: Path) -> None:
    database.backup()
    (database.backups / "nexus-broken.sqlite3").write_bytes(b"not a database")
    for name in ("nexus-broken.sqlite3", "missing.sqlite3", "../nexus.sqlite3"):
        with pytest.raises(RestoreError):
            database.restore(name)


def test_old_backups_make_room(database: Database) -> None:
    for _ in range(13):
        database.backup()
    listed = database.list_backups()
    assert len(listed) == 10
    # The newest first, with the names the window reads.
    newest = listed[0]
    assert set(newest) == {"name", "created_at", "bytes"} and newest["bytes"] > 0
    assert abs((datetime.fromisoformat(newest["created_at"]) - now()).total_seconds()) < 60
    assert [copy["created_at"] for copy in listed] == sorted((copy["created_at"] for copy in listed), reverse=True)


@pytest.mark.parametrize("query", ["", '"', "a AND", "NEAR(", "drop table; --", "élan vital", "a*b", "-x", "c++"])
def test_no_search_text_is_a_syntax_error(database: Database, query: str) -> None:
    match = full_text(query)
    if match:
        with database.session() as session:
            raw(session, "SELECT rowid FROM memories_search WHERE memories_search MATCH :match", match=match)


def test_lines_written_in_the_same_millisecond_keep_their_order(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An answer follows its question, even when both were written in one tick of the clock."""
    from nexus.infrastructure.database import repositories

    monkeypatch.setattr(repositories, "stamp", lambda: "2026-12-26T12:00:00.000+00:00")
    chats = Conversations(database)
    chat = chats.open()
    written = [f"line {number}" for number in range(40)]
    for line in written:
        chats.add(chat, "user", line)
    assert [row["text"] for row in chats.messages(chat)] == written
    assert [row["text"] for row in chats.messages(chat, 6)] == written[-6:]
