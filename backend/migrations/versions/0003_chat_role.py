"""Persist the advisory role for each general chat conversation."""

import sqlalchemy as sa
from alembic import op


revision = "0003_chat_role"
down_revision = "0002_general_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_conversations",
        sa.Column("chat_role", sa.String(length=64), nullable=False, server_default="Stakeholder"),
    )
    op.execute(sa.text("""
        UPDATE chat_conversations AS conversation
        SET chat_role = users.role
        FROM users
        WHERE conversation.user_id = users.id
          AND users.role IN (
              'Developer', 'BA / PO', 'QA Engineer', 'QA Lead', 'SDET',
              'Release Manager', 'DevSecOps', 'Eng Manager', 'Stakeholder', 'Admin'
          )
    """))


def downgrade() -> None:
    op.drop_column("chat_conversations", "chat_role")
