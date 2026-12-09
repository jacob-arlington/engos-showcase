"""Persist QA ownership for current RI-generated test cases."""

from alembic import op
import sqlalchemy as sa


revision = "0021_generated_case_assignments"
down_revision = "0020_generated_case_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_test_case_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("test_case_id", sa.String(length=36), sa.ForeignKey("generated_test_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_to_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_to_name", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("assigned_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_by_name", sa.String(length=160), nullable=False),
        sa.Column("assignment_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("action IN ('assigned', 'unassigned')", name="ck_generated_case_assignment_action"),
    )
    op.create_index("ix_generated_test_case_assignments_workspace_id", "generated_test_case_assignments", ["workspace_id"])
    op.create_index("ix_generated_test_case_assignments_project_id", "generated_test_case_assignments", ["project_id"])
    op.create_index("ix_generated_test_case_assignments_test_case_id", "generated_test_case_assignments", ["test_case_id"])
    op.create_index("ix_generated_test_case_assignments_assigned_to_user_id", "generated_test_case_assignments", ["assigned_to_user_id"])
    op.create_index("ix_generated_test_case_assignments_assigned_by_user_id", "generated_test_case_assignments", ["assigned_by_user_id"])
    op.create_index("ix_generated_case_assignment_history", "generated_test_case_assignments", ["test_case_id", "created_at"])
    op.create_index(
        "ix_generated_case_assignment_fingerprint",
        "generated_test_case_assignments",
        ["test_case_id", "assignment_fingerprint", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_generated_case_assignment_fingerprint", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_case_assignment_history", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_test_case_assignments_assigned_by_user_id", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_test_case_assignments_assigned_to_user_id", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_test_case_assignments_test_case_id", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_test_case_assignments_project_id", table_name="generated_test_case_assignments")
    op.drop_index("ix_generated_test_case_assignments_workspace_id", table_name="generated_test_case_assignments")
    op.drop_table("generated_test_case_assignments")
