"""Persist validated, normalized project evidence report summaries."""

import sqlalchemy as sa
from alembic import op


revision = "0006_evidence_artifacts"
down_revision = "0005_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence_artifacts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("artifact_format", sa.String(length=24), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "sha256", name="uq_evidence_project_digest"),
    )
    op.create_index("ix_evidence_artifacts_workspace_id", "evidence_artifacts", ["workspace_id"])
    op.create_index("ix_evidence_artifacts_project_id", "evidence_artifacts", ["project_id"])
    op.create_index("ix_evidence_artifacts_kind", "evidence_artifacts", ["kind"])
    op.create_index("ix_evidence_project_kind_created", "evidence_artifacts", ["project_id", "kind", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_evidence_project_kind_created", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_kind", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_project_id", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_workspace_id", table_name="evidence_artifacts")
    op.drop_table("evidence_artifacts")
