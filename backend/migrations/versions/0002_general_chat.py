"""Add user-scoped general chat history."""

import sqlalchemy as sa
from alembic import op


revision = "0002_general_chat"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_conversations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_conversations_user_id", "chat_conversations", ["user_id"])
    op.create_index("ix_chat_conversations_user_updated", "chat_conversations", ["user_id", "updated_at"])
    op.create_table(
        "general_chat_messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_general_chat_messages_conversation_id", "general_chat_messages", ["conversation_id"])
    op.create_index("ix_general_chat_conversation_created", "general_chat_messages", ["conversation_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_general_chat_conversation_created", table_name="general_chat_messages")
    op.drop_index("ix_general_chat_messages_conversation_id", table_name="general_chat_messages")
    op.drop_table("general_chat_messages")
    op.drop_index("ix_chat_conversations_user_updated", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_user_id", table_name="chat_conversations")
    op.drop_table("chat_conversations")
