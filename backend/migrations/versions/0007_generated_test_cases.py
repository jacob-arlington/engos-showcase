"""Persist RI-generated test cases with acceptance-criterion provenance."""

from alembic import op
import sqlalchemy as sa


revision = "0007_generated_test_cases"
down_revision = "0006_evidence_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_test_cases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acceptance_criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation_version", sa.String(length=40), nullable=False),
        sa.Column("generation_model", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("test_type", sa.String(length=32), nullable=False, server_default="functional"),
        sa.Column("steps_json", sa.JSON(), nullable=False),
        sa.Column("expected_result", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_generated_test_cases_workspace_id", "generated_test_cases", ["workspace_id"])
    op.create_index("ix_generated_test_project_created", "generated_test_cases", ["project_id", "created_at"])
    op.create_index("ix_generated_test_requirement", "generated_test_cases", ["requirement_id"])
    op.create_index("ix_generated_test_criterion", "generated_test_cases", ["acceptance_criterion_id"])
    op.create_index("ix_generated_test_analysis_run", "generated_test_cases", ["analysis_run_id"])


def downgrade() -> None:
    op.drop_index("ix_generated_test_analysis_run", table_name="generated_test_cases")
    op.drop_index("ix_generated_test_criterion", table_name="generated_test_cases")
    op.drop_index("ix_generated_test_requirement", table_name="generated_test_cases")
    op.drop_index("ix_generated_test_project_created", table_name="generated_test_cases")
    op.drop_index("ix_generated_test_cases_workspace_id", table_name="generated_test_cases")
    op.drop_table("generated_test_cases")
