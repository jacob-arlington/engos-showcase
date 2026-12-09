"""Link current selected provider test evidence to requirements."""

from alembic import op
import sqlalchemy as sa


revision = "0016_provider_evidence_links"
down_revision = "0015_evidence_link_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_evidence_links",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_record_id", sa.String(length=36), sa.ForeignKey("source_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("acceptance_criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=True),
        sa.Column("relation_type", sa.String(length=24), nullable=False, server_default="supports"),
        sa.Column("created_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_decision", sa.String(length=24), nullable=True),
        sa.Column("review_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_provider_evidence_links_workspace_id", "provider_evidence_links", ["workspace_id"])
    op.create_index("ix_provider_evidence_links_project_id", "provider_evidence_links", ["project_id"])
    op.create_index("ix_provider_evidence_links_source_record_id", "provider_evidence_links", ["source_record_id"])
    op.create_index("ix_provider_evidence_links_requirement_id", "provider_evidence_links", ["requirement_id"])
    op.create_index("ix_provider_evidence_links_created_by", "provider_evidence_links", ["created_by"])
    op.create_index("ix_provider_evidence_links_reviewed_by", "provider_evidence_links", ["reviewed_by"])
    op.create_index("ix_provider_evidence_links_project", "provider_evidence_links", ["project_id", "requirement_id"])
    op.create_index("ix_provider_evidence_links_source", "provider_evidence_links", ["source_record_id"])
    op.create_index("ix_provider_evidence_links_reviewed_at", "provider_evidence_links", ["project_id", "reviewed_at"])
    op.create_index(
        "uq_provider_evidence_link_without_criterion",
        "provider_evidence_links",
        ["source_record_id", "requirement_id", "relation_type"],
        unique=True,
        postgresql_where=sa.text("acceptance_criterion_id IS NULL"),
    )
    op.create_index(
        "uq_provider_evidence_criterion_link",
        "provider_evidence_links",
        ["source_record_id", "acceptance_criterion_id", "relation_type"],
        unique=True,
        postgresql_where=sa.text("acceptance_criterion_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("provider_evidence_links")
