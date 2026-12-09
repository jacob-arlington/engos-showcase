"""Persist role-authorized reviews of current test-result evidence."""

from alembic import op
import sqlalchemy as sa


revision = "0009_test_review_records"
down_revision = "0008_uat_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "test_review_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewer_name", sa.String(length=160), nullable=False),
        sa.Column("evidence_kind", sa.String(length=32), nullable=False),
        sa.Column("evidence_id", sa.String(length=320), nullable=False),
        sa.Column("evidence_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("evidence_title", sa.String(length=500), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("test_count", sa.Integer(), nullable=False),
        sa.Column("passed_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("evidence_kind IN ('pipeline_test_run', 'junit_report')", name="ck_test_review_evidence_kind"),
        sa.CheckConstraint("decision IN ('approved', 'rejected', 'needs_changes')", name="ck_test_review_decision"),
        sa.CheckConstraint("test_count >= 0 AND passed_count >= 0 AND failed_count >= 0", name="ck_test_review_nonnegative_counts"),
    )
    op.create_index("ix_test_review_records_workspace_id", "test_review_records", ["workspace_id"])
    op.create_index("ix_test_review_records_project_id", "test_review_records", ["project_id"])
    op.create_index("ix_test_review_records_reviewer_id", "test_review_records", ["reviewer_id"])
    op.create_index("ix_test_review_project_recorded", "test_review_records", ["project_id", "recorded_at"])
    op.create_index(
        "ix_test_review_evidence_fingerprint",
        "test_review_records",
        ["project_id", "evidence_kind", "evidence_id", "evidence_fingerprint"],
    )


def downgrade() -> None:
    op.drop_index("ix_test_review_evidence_fingerprint", table_name="test_review_records")
    op.drop_index("ix_test_review_project_recorded", table_name="test_review_records")
    op.drop_index("ix_test_review_records_reviewer_id", table_name="test_review_records")
    op.drop_index("ix_test_review_records_project_id", table_name="test_review_records")
    op.drop_index("ix_test_review_records_workspace_id", table_name="test_review_records")
    op.drop_table("test_review_records")
