"""Persist workspace invitations with expiring, hash-only tokens."""

import sqlalchemy as sa
from alembic import op


revision = "0012_workspace_invitations"
down_revision = "0011_llm_usage_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace_invitations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("accepted_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_workspace_invitation_token_hash"),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="ck_workspace_invitation_status"),
    )
    op.create_index("ix_workspace_invitations_workspace_id", "workspace_invitations", ["workspace_id"])
    op.create_index("ix_workspace_invitations_status", "workspace_invitations", ["status"])
    op.create_index("ix_workspace_invitations_created_by", "workspace_invitations", ["created_by"])
    op.create_index("ix_workspace_invitations_accepted_by", "workspace_invitations", ["accepted_by"])
    op.create_index("ix_workspace_invitations_expires_at", "workspace_invitations", ["expires_at"])
    op.create_index(
        "ix_workspace_invitation_workspace_status_expiry",
        "workspace_invitations",
        ["workspace_id", "status", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_workspace_invitation_workspace_status_expiry", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_expires_at", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_accepted_by", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_created_by", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_status", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_workspace_id", table_name="workspace_invitations")
    op.drop_table("workspace_invitations")
