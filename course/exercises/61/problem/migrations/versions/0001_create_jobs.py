"""Create the jobs table.

Revision ID: 0001
Revises:
Create Date: 2026-12-28

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Alembic reads these four names to put the migrations in order. This is the first, so it revises nothing.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Make the jobs table as main.JobRecord describes it: every column, with its type and whether it may be empty,
    the two CHECK rules by their names, and sqlite_autoincrement, so a job's number is never used again."""
    raise NotImplementedError("Not implemented: upgrade")


def downgrade() -> None:
    """Undo upgrade: drop the jobs table."""
    raise NotImplementedError("Not implemented: downgrade")
