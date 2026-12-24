from alembic import context
from sqlalchemy import create_engine

from nexus.infrastructure.database.tables import Base


def include(_object: object, name: str | None, kind: str, _reflected: bool, _compare: object) -> bool:
    """Full-text tables are created by hand and owned by SQLite."""
    return not (kind == "table" and name is not None and "_search" in name)


def run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        include_object=include,
    )
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    run(given)
else:
    with create_engine(context.config.get_main_option("sqlalchemy.url") or "sqlite://").begin() as own:
        run(own)
