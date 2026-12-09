"""Persist role-gated decisions and freshness fingerprints for evidence links."""

from alembic import op
import sqlalchemy as sa


revision = "0015_evidence_link_reviews"
down_revision = "0014_evidence_requirement_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("evidence_requirement_links", sa.Column("review_decision", sa.String(length=24), nullable=True))
    op.add_column("evidence_requirement_links", sa.Column("review_fingerprint", sa.String(length=64), nullable=True))
    op.add_column(
        "evidence_requirement_links",
        sa.Column("reviewed_by", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("evidence_requirement_links", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_evidence_requirement_links_reviewed_at", "evidence_requirement_links", ["project_id", "reviewed_at"])


def downgrade() -> None:
    op.drop_index("ix_evidence_requirement_links_reviewed_at", table_name="evidence_requirement_links")
    op.drop_column("evidence_requirement_links", "reviewed_at")
    op.drop_column("evidence_requirement_links", "reviewed_by")
    op.drop_column("evidence_requirement_links", "review_fingerprint")
    op.drop_column("evidence_requirement_links", "review_decision")
