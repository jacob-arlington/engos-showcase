"""Persist assigned UAT execution results and participant sign-offs."""

from alembic import op
import sqlalchemy as sa


revision = "0008_uat_workflow"
down_revision = "0007_generated_test_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "uat_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_uat_sessions_workspace_id", "uat_sessions", ["workspace_id"])
    op.create_index("ix_uat_sessions_project_id", "uat_sessions", ["project_id"])
    op.create_index("ix_uat_sessions_requirement_id", "uat_sessions", ["requirement_id"])
    op.create_index("ix_uat_session_project_status_due", "uat_sessions", ["project_id", "status", "due_on"])

    op.create_table(
        "uat_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("uat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("execution_status", sa.String(length=24), nullable=False, server_default="not_started"),
        sa.Column("execution_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signoff_decision", sa.String(length=24), nullable=True),
        sa.Column("signoff_comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("signed_off_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "user_id", name="uq_uat_assignment_session_user"),
    )
    op.create_index("ix_uat_assignments_session_id", "uat_assignments", ["session_id"])
    op.create_index("ix_uat_assignments_user_id", "uat_assignments", ["user_id"])
    op.create_index("ix_uat_assignment_session_status", "uat_assignments", ["session_id", "execution_status", "signoff_decision"])


def downgrade() -> None:
    op.drop_index("ix_uat_assignment_session_status", table_name="uat_assignments")
    op.drop_index("ix_uat_assignments_user_id", table_name="uat_assignments")
    op.drop_index("ix_uat_assignments_session_id", table_name="uat_assignments")
    op.drop_table("uat_assignments")
    op.drop_index("ix_uat_session_project_status_due", table_name="uat_sessions")
    op.drop_index("ix_uat_sessions_requirement_id", table_name="uat_sessions")
    op.drop_index("ix_uat_sessions_project_id", table_name="uat_sessions")
    op.drop_index("ix_uat_sessions_workspace_id", table_name="uat_sessions")
    op.drop_table("uat_sessions")
