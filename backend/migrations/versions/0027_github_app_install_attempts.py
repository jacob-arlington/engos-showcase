"""Persist one-time GitHub App installation state."""

from alembic import op
import sqlalchemy as sa


revision = "0027_github_app_install_attempts"
down_revision = "0026_agent_task_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "github_app_install_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("return_hash", sa.String(length=1000), nullable=False, server_default="#/dashboard"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("state_hash", name="uq_github_app_install_attempt_state_hash"),
    )
    for column in ("workspace_id", "project_id", "user_id", "status", "expires_at"):
        op.create_index(f"ix_github_app_install_attempts_{column}", "github_app_install_attempts", [column])
    op.create_index(
        "ix_github_app_install_attempt_project",
        "github_app_install_attempts",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_github_app_install_attempt_project", table_name="github_app_install_attempts")
    for column in ("expires_at", "status", "user_id", "project_id", "workspace_id"):
        op.drop_index(f"ix_github_app_install_attempts_{column}", table_name="github_app_install_attempts")
    op.drop_table("github_app_install_attempts")
