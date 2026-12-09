"""Persist project rollback plans and independently verified exercises."""

from alembic import op
import sqlalchemy as sa


revision = "0018_release_rollback"
down_revision = "0017_release_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "release_rollback_plans",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_reference", sa.String(length=180), nullable=False),
        sa.Column("target_environment", sa.String(length=120), nullable=False),
        sa.Column("trigger_criteria", sa.Text(), nullable=False),
        sa.Column("procedure_steps", sa.JSON(), nullable=False),
        sa.Column("success_criteria", sa.Text(), nullable=False),
        sa.Column("plan_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'retired')", name="ck_release_rollback_plan_status"),
    )
    for column in ("workspace_id", "project_id", "plan_fingerprint", "status", "created_by_user_id", "updated_by_user_id", "created_at", "updated_at"):
        op.create_index(f"ix_release_rollback_plans_{column}", "release_rollback_plans", [column])
    op.create_index(
        "ix_release_rollback_plans_project_status",
        "release_rollback_plans",
        ["project_id", "status", "updated_at"],
    )
    op.create_index(
        "uq_release_rollback_plan_project_release_target",
        "release_rollback_plans",
        ["project_id", sa.text("lower(release_reference)"), sa.text("lower(target_environment)")],
        unique=True,
    )

    op.create_table(
        "release_rollback_exercises",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", sa.String(length=36), sa.ForeignKey("release_rollback_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("tested_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verification_status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("verified_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_note", sa.Text(), nullable=False, server_default=""),
        sa.CheckConstraint("outcome IN ('passed', 'failed', 'blocked')", name="ck_release_rollback_exercise_outcome"),
        sa.CheckConstraint("verification_status IN ('pending', 'verified', 'rejected')", name="ck_release_rollback_exercise_verification"),
    )
    for column in (
        "workspace_id", "project_id", "plan_id", "plan_fingerprint", "tested_by_user_id",
        "tested_at", "verification_status", "verified_by_user_id",
    ):
        op.create_index(f"ix_release_rollback_exercises_{column}", "release_rollback_exercises", [column])
    op.create_index(
        "ix_release_rollback_exercises_plan_tested",
        "release_rollback_exercises",
        ["plan_id", "tested_at"],
    )
    op.create_index(
        "ix_release_rollback_exercises_project_tested",
        "release_rollback_exercises",
        ["project_id", "tested_at"],
    )


def downgrade() -> None:
    op.drop_table("release_rollback_exercises")
    op.drop_table("release_rollback_plans")
