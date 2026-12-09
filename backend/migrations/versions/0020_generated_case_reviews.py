"""Persist role-gated reviews for RI-generated test cases."""

from alembic import op
import sqlalchemy as sa


revision = "0020_generated_case_reviews"
down_revision = "0019_release_rollback_telemetry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_test_case_reviews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("test_case_id", sa.String(length=36), sa.ForeignKey("generated_test_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewer_name", sa.String(length=160), nullable=False),
        sa.Column("review_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected', 'needs_changes')",
            name="ck_generated_case_review_decision",
        ),
    )
    op.create_index("ix_generated_test_case_reviews_workspace_id", "generated_test_case_reviews", ["workspace_id"])
    op.create_index("ix_generated_test_case_reviews_project_id", "generated_test_case_reviews", ["project_id"])
    op.create_index("ix_generated_test_case_reviews_test_case_id", "generated_test_case_reviews", ["test_case_id"])
    op.create_index("ix_generated_test_case_reviews_reviewer_id", "generated_test_case_reviews", ["reviewer_id"])
    op.create_index("ix_generated_case_review_history", "generated_test_case_reviews", ["test_case_id", "created_at"])
    op.create_index(
        "ix_generated_case_review_fingerprint",
        "generated_test_case_reviews",
        ["test_case_id", "review_fingerprint", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_generated_case_review_fingerprint", table_name="generated_test_case_reviews")
    op.drop_index("ix_generated_case_review_history", table_name="generated_test_case_reviews")
    op.drop_index("ix_generated_test_case_reviews_reviewer_id", table_name="generated_test_case_reviews")
    op.drop_index("ix_generated_test_case_reviews_test_case_id", table_name="generated_test_case_reviews")
    op.drop_index("ix_generated_test_case_reviews_project_id", table_name="generated_test_case_reviews")
    op.drop_index("ix_generated_test_case_reviews_workspace_id", table_name="generated_test_case_reviews")
    op.drop_table("generated_test_case_reviews")
