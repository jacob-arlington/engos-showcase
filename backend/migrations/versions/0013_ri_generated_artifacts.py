"""Persist RI-generated BDD scenarios and domain patterns.

Revision ID: 0013_ri_generated_artifacts
Revises: 0012_workspace_invitations
"""

from alembic import op
import sqlalchemy as sa


revision = "0013_ri_generated_artifacts"
down_revision = "0012_workspace_invitations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "generated_bdd_scenarios",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acceptance_criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation_version", sa.String(length=40), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("given_clause", sa.Text(), nullable=False),
        sa.Column("when_clause", sa.Text(), nullable=False),
        sa.Column("then_clause", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'approved', 'needs_refinement', 'archived')", name="ck_generated_bdd_scenario_status"),
    )
    op.create_index("ix_generated_bdd_scenarios_workspace_id", "generated_bdd_scenarios", ["workspace_id"])
    op.create_index("ix_generated_bdd_scenario_project_created", "generated_bdd_scenarios", ["project_id", "created_at"])
    op.create_index("ix_generated_bdd_scenario_requirement", "generated_bdd_scenarios", ["requirement_id"])
    op.create_index("ix_generated_bdd_scenario_criterion", "generated_bdd_scenarios", ["acceptance_criterion_id"])
    op.create_index("ix_generated_bdd_scenario_analysis_run", "generated_bdd_scenarios", ["analysis_run_id"])

    op.create_table(
        "generated_domain_patterns",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acceptance_criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False),
        sa.Column("analysis_run_id", sa.String(length=36), sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation_version", sa.String(length=40), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("rule_text", sa.Text(), nullable=False),
        sa.Column("pattern_category", sa.String(length=32), nullable=False, server_default="other"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="proposed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('proposed', 'validated', 'rejected', 'archived')", name="ck_generated_domain_pattern_status"),
        sa.CheckConstraint("pattern_category IN ('workflow', 'policy', 'calculation', 'data', 'security', 'other')", name="ck_generated_domain_pattern_category"),
    )
    op.create_index("ix_generated_domain_patterns_workspace_id", "generated_domain_patterns", ["workspace_id"])
    op.create_index("ix_generated_domain_pattern_project_created", "generated_domain_patterns", ["project_id", "created_at"])
    op.create_index("ix_generated_domain_pattern_requirement", "generated_domain_patterns", ["requirement_id"])
    op.create_index("ix_generated_domain_pattern_criterion", "generated_domain_patterns", ["acceptance_criterion_id"])
    op.create_index("ix_generated_domain_pattern_analysis_run", "generated_domain_patterns", ["analysis_run_id"])


def downgrade() -> None:
    op.drop_index("ix_generated_domain_pattern_analysis_run", table_name="generated_domain_patterns")
    op.drop_index("ix_generated_domain_pattern_criterion", table_name="generated_domain_patterns")
    op.drop_index("ix_generated_domain_pattern_requirement", table_name="generated_domain_patterns")
    op.drop_index("ix_generated_domain_pattern_project_created", table_name="generated_domain_patterns")
    op.drop_index("ix_generated_domain_patterns_workspace_id", table_name="generated_domain_patterns")
    op.drop_table("generated_domain_patterns")

    op.drop_index("ix_generated_bdd_scenario_analysis_run", table_name="generated_bdd_scenarios")
    op.drop_index("ix_generated_bdd_scenario_criterion", table_name="generated_bdd_scenarios")
    op.drop_index("ix_generated_bdd_scenario_requirement", table_name="generated_bdd_scenarios")
    op.drop_index("ix_generated_bdd_scenario_project_created", table_name="generated_bdd_scenarios")
    op.drop_index("ix_generated_bdd_scenarios_workspace_id", table_name="generated_bdd_scenarios")
    op.drop_table("generated_bdd_scenarios")
