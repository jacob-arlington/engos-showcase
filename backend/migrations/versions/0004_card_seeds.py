"""Persist development-only module card seed records."""

import sqlalchemy as sa
from alembic import op


revision = "0004_card_seeds"
down_revision = "0003_chat_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "card_seeds",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("view", sa.String(length=32), nullable=False),
        sa.Column("project_name", sa.String(length=180), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("view", "project_name", "role", "title", name="uq_card_seed_context_title"),
    )
    op.create_index("ix_card_seeds_view", "card_seeds", ["view"])


def downgrade() -> None:
    op.drop_index("ix_card_seeds_view", table_name="card_seeds")
    op.drop_table("card_seeds")
