"""Persist framework-specific drafts, QA reviews, and exact JUnit execution links."""

from alembic import op
import sqlalchemy as sa


revision = "0022_automation_artifacts"
down_revision = "0021_generated_case_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_automation_artifacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("test_case_id", sa.String(length=36), sa.ForeignKey("generated_test_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("generation_version", sa.String(length=40), nullable=False),
        sa.Column("generation_model", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("framework", sa.String(length=80), nullable=False),
        sa.Column("language", sa.String(length=80), nullable=False),
        sa.Column("file_name", sa.String(length=180), nullable=False, server_default="test-automation"),
        sa.Column("source_code", sa.Text(), nullable=False, server_default=""),
        sa.Column("missing_context_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'draft', 'needs_context', 'failed', 'archived')",
            name="ck_generated_automation_artifact_status",
        ),
    )
    for column in ("workspace_id", "project_id", "test_case_id", "requested_by_user_id", "source_fingerprint"):
        op.create_index(f"ix_generated_automation_artifacts_{column}", "generated_automation_artifacts", [column])
    op.create_index("ix_generated_automation_project_created", "generated_automation_artifacts", ["project_id", "created_at"])
    op.create_index("ix_generated_automation_case_created", "generated_automation_artifacts", ["test_case_id", "created_at"])
    op.create_index("ix_generated_automation_status", "generated_automation_artifacts", ["project_id", "status"])

    op.create_table(
        "generated_automation_artifact_reviews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("automation_artifact_id", sa.String(length=36), sa.ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewer_name", sa.String(length=160), nullable=False),
        sa.Column("review_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'rejected', 'needs_changes')", name="ck_generated_automation_review_decision"),
    )
    for column in ("workspace_id", "project_id", "automation_artifact_id", "reviewer_id"):
        op.create_index(f"ix_generated_automation_artifact_reviews_{column}", "generated_automation_artifact_reviews", [column])
    op.create_index("ix_generated_automation_review_history", "generated_automation_artifact_reviews", ["automation_artifact_id", "created_at"])
    op.create_index(
        "ix_generated_automation_review_fingerprint",
        "generated_automation_artifact_reviews",
        ["automation_artifact_id", "review_fingerprint", "created_at"],
    )

    op.create_table(
        "automation_execution_links",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("automation_artifact_id", sa.String(length=36), sa.ForeignKey("generated_automation_artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_artifact_id", sa.String(length=36), sa.ForeignKey("evidence_artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_sha256", sa.String(length=64), nullable=False),
        sa.Column("case_key", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("link_reason", sa.Text(), nullable=False),
        sa.Column("linked_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("linked_by_name", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "automation_artifact_id", "evidence_artifact_id", "case_key",
            name="uq_automation_execution_evidence_case",
        ),
        sa.CheckConstraint("outcome IN ('passed', 'failed', 'error', 'skipped')", name="ck_automation_execution_outcome"),
    )
    for column in ("workspace_id", "project_id", "automation_artifact_id", "evidence_artifact_id", "linked_by_user_id"):
        op.create_index(f"ix_automation_execution_links_{column}", "automation_execution_links", [column])
    op.create_index("ix_automation_execution_project_created", "automation_execution_links", ["project_id", "created_at"])
    op.create_index("ix_automation_execution_case", "automation_execution_links", ["automation_artifact_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_automation_execution_case", table_name="automation_execution_links")
    op.drop_index("ix_automation_execution_project_created", table_name="automation_execution_links")
    for column in ("workspace_id", "project_id", "automation_artifact_id", "evidence_artifact_id", "linked_by_user_id"):
        op.drop_index(f"ix_automation_execution_links_{column}", table_name="automation_execution_links")
    op.drop_table("automation_execution_links")

    op.drop_index("ix_generated_automation_review_fingerprint", table_name="generated_automation_artifact_reviews")
    op.drop_index("ix_generated_automation_review_history", table_name="generated_automation_artifact_reviews")
    for column in ("workspace_id", "project_id", "automation_artifact_id", "reviewer_id"):
        op.drop_index(f"ix_generated_automation_artifact_reviews_{column}", table_name="generated_automation_artifact_reviews")
    op.drop_table("generated_automation_artifact_reviews")

    op.drop_index("ix_generated_automation_status", table_name="generated_automation_artifacts")
    op.drop_index("ix_generated_automation_case_created", table_name="generated_automation_artifacts")
    op.drop_index("ix_generated_automation_project_created", table_name="generated_automation_artifacts")
    for column in ("workspace_id", "project_id", "test_case_id", "requested_by_user_id", "source_fingerprint"):
        op.drop_index(f"ix_generated_automation_artifacts_{column}", table_name="generated_automation_artifacts")
    op.drop_table("generated_automation_artifacts")
