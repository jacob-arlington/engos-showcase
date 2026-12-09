"""Add provider-bound rollback execution telemetry configuration."""

from alembic import op
import sqlalchemy as sa


revision = "0019_release_rollback_telemetry"
down_revision = "0018_release_rollback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("release_rollback_plans") as batch_op:
        batch_op.add_column(sa.Column("rollback_reference", sa.String(length=180), nullable=True))
        batch_op.add_column(sa.Column("automation_provider", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("automation_operation", sa.String(length=255), nullable=True))
        batch_op.create_check_constraint(
            "ck_release_rollback_plan_telemetry_config",
            "(rollback_reference IS NULL AND automation_provider IS NULL AND automation_operation IS NULL) OR "
            "(rollback_reference IS NOT NULL AND length(trim(rollback_reference)) > 0 "
            "AND automation_provider IN ('github', 'gitlab') "
            "AND automation_operation IS NOT NULL AND length(trim(automation_operation)) > 0)",
        )


def downgrade() -> None:
    with op.batch_alter_table("release_rollback_plans") as batch_op:
        batch_op.drop_constraint("ck_release_rollback_plan_telemetry_config", type_="check")
        batch_op.drop_column("automation_operation")
        batch_op.drop_column("automation_provider")
        batch_op.drop_column("rollback_reference")
