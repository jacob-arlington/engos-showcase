"""Persist explicit links from uploaded evidence to requirements and criteria."""

from alembic import op
import sqlalchemy as sa


revision = "0014_evidence_requirement_links"
down_revision = "0013_ri_generated_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence_requirement_links",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_artifact_id", sa.String(length=36), sa.ForeignKey("evidence_artifacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acceptance_criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=True),
        sa.Column("relation_type", sa.String(length=24), nullable=False, server_default="supports"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_requirement_links_workspace_id", "evidence_requirement_links", ["workspace_id"])
    op.create_index("ix_evidence_requirement_links_project_id", "evidence_requirement_links", ["project_id"])
    op.create_index("ix_evidence_requirement_links_project", "evidence_requirement_links", ["project_id", "requirement_id"])
    op.create_index("ix_evidence_requirement_links_artifact", "evidence_requirement_links", ["evidence_artifact_id"])
    op.create_index(
        "uq_evidence_requirement_link_without_criterion",
        "evidence_requirement_links",
        ["evidence_artifact_id", "requirement_id", "relation_type"],
        unique=True,
        sqlite_where=sa.text("acceptance_criterion_id IS NULL"),
        postgresql_where=sa.text("acceptance_criterion_id IS NULL"),
    )
    op.create_index(
        "uq_evidence_criterion_link",
        "evidence_requirement_links",
        ["evidence_artifact_id", "acceptance_criterion_id", "relation_type"],
        unique=True,
        sqlite_where=sa.text("acceptance_criterion_id IS NOT NULL"),
        postgresql_where=sa.text("acceptance_criterion_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_evidence_criterion_link", table_name="evidence_requirement_links")
    op.drop_index("uq_evidence_requirement_link_without_criterion", table_name="evidence_requirement_links")
    op.drop_index("ix_evidence_requirement_links_artifact", table_name="evidence_requirement_links")
    op.drop_index("ix_evidence_requirement_links_project", table_name="evidence_requirement_links")
    op.drop_index("ix_evidence_requirement_links_project_id", table_name="evidence_requirement_links")
    op.drop_index("ix_evidence_requirement_links_workspace_id", table_name="evidence_requirement_links")
    op.drop_table("evidence_requirement_links")
