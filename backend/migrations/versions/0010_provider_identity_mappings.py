"""Persist explicit provider-assignee to workspace-member mappings."""

from alembic import op
import sqlalchemy as sa


revision = "0010_provider_identity_mappings"
down_revision = "0009_test_review_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_identity_mappings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.String(length=36), sa.ForeignKey("integration_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_identity_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mapped_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("connection_id", "provider_identity_hash", name="uq_provider_identity_connection_hash"),
        sa.CheckConstraint("length(provider_identity_hash) = 64", name="ck_provider_identity_hash_length"),
    )
    op.create_index("ix_provider_identity_mappings_workspace_id", "provider_identity_mappings", ["workspace_id"])
    op.create_index("ix_provider_identity_mappings_project_id", "provider_identity_mappings", ["project_id"])
    op.create_index("ix_provider_identity_mappings_connection_id", "provider_identity_mappings", ["connection_id"])
    op.create_index("ix_provider_identity_mappings_user_id", "provider_identity_mappings", ["user_id"])
    op.create_index("ix_provider_identity_project_user", "provider_identity_mappings", ["project_id", "user_id"])


def downgrade() -> None:
    op.drop_index("ix_provider_identity_project_user", table_name="provider_identity_mappings")
    op.drop_index("ix_provider_identity_mappings_user_id", table_name="provider_identity_mappings")
    op.drop_index("ix_provider_identity_mappings_connection_id", table_name="provider_identity_mappings")
    op.drop_index("ix_provider_identity_mappings_project_id", table_name="provider_identity_mappings")
    op.drop_index("ix_provider_identity_mappings_workspace_id", table_name="provider_identity_mappings")
    op.drop_table("provider_identity_mappings")
