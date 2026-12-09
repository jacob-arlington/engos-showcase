"""Persist owner and status history for evidence-backed executive actions."""

from alembic import op
import sqlalchemy as sa


revision = "0025_exec_action_workflow"
down_revision = "0024_auto_artifact_assign"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "executive_action_workflow_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("assigned_to_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_to_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("changed_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("changed_by_name", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('conflict', 'acceptance_criterion')",
            name="ck_exec_action_source_type",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'blocked', 'done')",
            name="ck_exec_action_status",
        ),
    )
    op.create_index(
        "ix_exec_action_workflow_source",
        "executive_action_workflow_events",
        ["project_id", "source_type", "source_id", "created_at"],
    )
    op.create_index(
        "ix_exec_action_workflow_workspace",
        "executive_action_workflow_events",
        ["workspace_id"],
    )
    op.create_index(
        "ix_exec_action_workflow_assignee",
        "executive_action_workflow_events",
        ["assigned_to_user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_exec_action_workflow_assignee", table_name="executive_action_workflow_events")
    op.drop_index("ix_exec_action_workflow_workspace", table_name="executive_action_workflow_events")
    op.drop_index("ix_exec_action_workflow_source", table_name="executive_action_workflow_events")
    op.drop_table("executive_action_workflow_events")
