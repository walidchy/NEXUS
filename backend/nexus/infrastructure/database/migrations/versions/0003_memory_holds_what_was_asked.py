"""Memory holds what the user asked NEXUS to remember"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_MEMORIES = sa.table(
    "memories", sa.column("id", sa.String), sa.column("type", sa.String), sa.column("pinned", sa.Boolean)
)
_ENTITIES = sa.table("memory_entities", sa.column("memory_id", sa.String))


def upgrade() -> None:
    # Until 0.5 every plan that changed something left a line in the memory, unasked. History holds the same
    # plans, with what was seen after each step. A line that the user pinned was chosen, and stays.
    unasked = sa.and_(_MEMORIES.c.type == "episode", _MEMORIES.c.pinned.is_(False))
    op.execute(_ENTITIES.delete().where(_ENTITIES.c.memory_id.in_(sa.select(_MEMORIES.c.id).where(unasked))))
    op.execute(_MEMORIES.delete().where(unasked))


def downgrade() -> None:
    """Nothing is written back: the plans those lines came from are still in History."""
