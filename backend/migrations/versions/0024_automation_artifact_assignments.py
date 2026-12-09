"""Add fingerprint-bound, append-only automation reviewer assignments."""

from alembic import op
import sqlalchemy as sa


revision = "0024_auto_artifact_assign"
down_revision = "0023_provider_case_results"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_automation_artifact_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("automation_artifact_id", sa.String(length=36), sa.ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_to_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_to_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("assigned_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_by_name", sa.String(length=160), nullable=False),
        sa.Column("assignment_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('assigned', 'unassigned')", name="ck_generated_automation_assignment_action"),
    )
    for name, column in (
        ("ix_auto_assign_workspace", "workspace_id"),
        ("ix_auto_assign_project", "project_id"),
        ("ix_auto_assign_assignee", "assigned_to_user_id"),
        ("ix_auto_assign_assigner", "assigned_by_user_id"),
    ):
        op.create_index(name, "generated_automation_artifact_assignments", [column])
    op.create_index(
        "ix_generated_automation_assignment_history",
        "generated_automation_artifact_assignments",
        ["automation_artifact_id", "created_at"],
    )
    op.create_index(
        "ix_generated_automation_assignment_fingerprint",
        "generated_automation_artifact_assignments",
        ["automation_artifact_id", "assignment_fingerprint", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_generated_automation_assignment_fingerprint", table_name="generated_automation_artifact_assignments")
    op.drop_index("ix_generated_automation_assignment_history", table_name="generated_automation_artifact_assignments")
    for name in (
        "ix_auto_assign_assigner",
        "ix_auto_assign_assignee",
        "ix_auto_assign_project",
        "ix_auto_assign_workspace",
    ):
        op.drop_index(name, table_name="generated_automation_artifact_assignments")
    op.drop_table("generated_automation_artifact_assignments")
