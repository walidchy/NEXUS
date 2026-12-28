"""Opening, migrating, backing up and restoring the database file."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event
from sqlalchemy.engine import CursorResult, Engine, Result
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from nexus.domain.clock import now, stamp

MIGRATIONS = Path(__file__).parent / "migrations"
KEEP_BACKUPS = 10


class RestoreError(Exception):
    """The chosen file cannot replace the current data."""


class Database:
    def __init__(self, path: Path | None = None) -> None:
        """`None` keeps everything in memory, for tests and one-off commands."""
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.engine = self._open()
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.migrate()

    def _open(self) -> Engine:
        if self.path is None:
            engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        else:
            engine = create_engine(f"sqlite:///{self.path}", connect_args={"check_same_thread": False, "timeout": 10})
        event.listen(engine, "connect", _configure)
        return engine

    # -- migrations ---------------------------------------------------------------------------

    @staticmethod
    def config(connection: Any = None) -> Config:
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS))
        config.attributes["connection"] = connection
        return config

    @classmethod
    def head(cls) -> str:
        head = ScriptDirectory.from_config(cls.config()).get_current_head()
        assert head is not None
        return head

    def revision(self) -> str | None:
        with self.engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def migrate(self) -> None:
        current = self.revision()
        if current == self.head():
            return
        known = {script.revision for script in ScriptDirectory.from_config(self.config()).walk_revisions()}
        if current is not None and current not in known:
            raise RuntimeError("This data was written by a newer version of NEXUS. Update the application.")
        if current is not None:
            self.backup("before-update")
        with self.engine.begin() as connection:
            command.upgrade(self.config(connection), "head")

    # -- sessions -----------------------------------------------------------------------------

    @contextmanager
    def session(self) -> Iterator[Session]:
        """One transaction. SQLite has a single writer, so sessions take turns inside NEXUS."""
        with self._lock, self._sessions.begin() as session:
            yield session

    # -- backup and restore -------------------------------------------------------------------

    @property
    def backups(self) -> Path:
        if self.path is None:
            raise RestoreError("Data kept in memory has no backups.")
        return self.path.parent / "backups"

    def list_backups(self) -> list[dict[str, Any]]:
        if self.path is None or not self.backups.is_dir():
            return []
        files = sorted(
            ((file.stat(), file.name) for file in self.backups.glob("nexus-*.sqlite3")),
            key=lambda found: found[0].st_mtime,
            reverse=True,
        )
        return [
            {"name": name, "created_at": stamp(datetime.fromtimestamp(facts.st_mtime, UTC)), "bytes": facts.st_size}
            for facts, name in files
        ]

    def backup(self, label: str = "manual") -> Path:
        """A consistent copy, even while NEXUS is writing."""
        self.backups.mkdir(parents=True, exist_ok=True)
        target = self.backups / f"nexus-{now():%Y%m%d-%H%M%S-%f}-{label}.sqlite3"
        with (
            self._lock,
            closing(sqlite3.connect(str(self.path))) as source,
            closing(sqlite3.connect(target)) as copy,
        ):
            source.backup(copy)
        for old in sorted(self.backups.glob("nexus-*.sqlite3"), key=lambda file: file.stat().st_mtime)[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
        return target

    def restore(self, name: str) -> Path:
        """Replace the data with a backup. The current data is backed up first, and returned."""
        source = self.backups / name
        if Path(name).name != name or not source.is_file():
            raise RestoreError("This backup does not exist.")
        self._inspect(source)
        with self._lock:
            safety = self.backup("before-restore")
            self.engine.dispose()
            with (
                closing(sqlite3.connect(source)) as copy,
                closing(sqlite3.connect(str(self.path))) as current,
            ):
                copy.backup(current)
            self.migrate()
        return safety

    def _inspect(self, file: Path) -> None:
        try:
            with closing(sqlite3.connect(f"file:{file.as_posix()}?mode=ro", uri=True)) as connection:
                healthy = connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.Error as error:
            raise RestoreError("This file is not a NEXUS backup.") from error
        known = {script.revision for script in ScriptDirectory.from_config(self.config()).walk_revisions()}
        if not healthy or row is None or row[0] not in known:
            raise RestoreError("This backup is damaged or comes from a newer version of NEXUS.")

    def close(self) -> None:
        self.engine.dispose()


def changed(result: Result[Any]) -> int:
    """How many rows an update or a delete touched."""
    return cast("CursorResult[Any]", result).rowcount


def _configure(connection: sqlite3.Connection, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    connection.execute("PRAGMA busy_timeout = 10000")
