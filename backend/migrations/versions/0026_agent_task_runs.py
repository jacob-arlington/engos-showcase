"""Persist lifecycle telemetry for EngOS AI worker tasks."""

from alembic import op
import sqlalchemy as sa


revision = "0026_agent_task_runs"
down_revision = "0025_exec_action_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_task_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "task_type IN ('ri_analysis', 'automation_generation')",
            name="ck_agent_task_run_type",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')",
            name="ck_agent_task_run_status",
        ),
    )
    for column in ("workspace_id", "project_id", "requested_by_user_id", "task_type", "source_id", "status", "queued_at"):
        op.create_index(f"ix_agent_task_runs_{column}", "agent_task_runs", [column])
    op.create_index(
        "ix_agent_task_scope_status",
        "agent_task_runs",
        ["workspace_id", "project_id", "status"],
    )
    op.create_index(
        "ix_agent_task_scope_queued",
        "agent_task_runs",
        ["workspace_id", "project_id", "queued_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_agent_task_scope_queued", table_name="agent_task_runs")
    op.drop_index("ix_agent_task_scope_status", table_name="agent_task_runs")
    for column in ("queued_at", "status", "source_id", "task_type", "requested_by_user_id", "project_id", "workspace_id"):
        op.drop_index(f"ix_agent_task_runs_{column}", table_name="agent_task_runs")
    op.drop_table("agent_task_runs")
