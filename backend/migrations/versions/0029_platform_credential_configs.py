"""Add encrypted, global platform provider configuration."""

from alembic import op
import sqlalchemy as sa


revision = "0029_platform_credential_configs"
down_revision = "0028_integration_oauth_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_credential_configs",
        sa.Column("group_id", sa.String(length=36), primary_key=True),
        sa.Column("encrypted_values", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("platform_credential_configs")
