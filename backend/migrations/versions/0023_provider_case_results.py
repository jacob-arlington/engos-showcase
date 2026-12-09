"""Allow automation links to current per-case provider test results."""

from alembic import op
import sqlalchemy as sa


revision = "0023_provider_case_results"
down_revision = "0022_automation_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "automation_execution_links",
        "evidence_artifact_id",
        existing_type=sa.String(length=36),
        nullable=True,
    )
    op.add_column(
        "automation_execution_links",
        sa.Column("source_record_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_automation_execution_links_source_record_id_source_records",
        "automation_execution_links",
        "source_records",
        ["source_record_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_automation_execution_source_case",
        "automation_execution_links",
        ["automation_artifact_id", "source_record_id", "case_key"],
    )
    op.create_check_constraint(
        "ck_automation_execution_link_evidence_source",
        "automation_execution_links",
        "(evidence_artifact_id IS NOT NULL AND source_record_id IS NULL) OR "
        "(evidence_artifact_id IS NULL AND source_record_id IS NOT NULL)",
    )
    op.create_index(
        "ix_automation_execution_links_source_record_id",
        "automation_execution_links",
        ["source_record_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_automation_execution_links_source_record_id",
        table_name="automation_execution_links",
    )
    op.drop_constraint(
        "ck_automation_execution_link_evidence_source",
        "automation_execution_links",
        type_="check",
    )
    op.drop_constraint(
        "uq_automation_execution_source_case",
        "automation_execution_links",
        type_="unique",
    )
    op.drop_constraint(
        "fk_automation_execution_links_source_record_id_source_records",
        "automation_execution_links",
        type_="foreignkey",
    )
    op.drop_column("automation_execution_links", "source_record_id")
    op.alter_column(
        "automation_execution_links",
        "evidence_artifact_id",
        existing_type=sa.String(length=36),
        nullable=False,
    )
