"""Record GitHub user identities verified against an app installation."""

from alembic import op
import sqlalchemy as sa

revision = "0053_github_user_identities"
down_revision = "0052_sprint_qa_complete_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "github_user_identities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("connection_id", sa.String(36), sa.ForeignKey("integration_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_identity_hash", sa.String(64), nullable=False),
        sa.Column("authorized_repository_ids", sa.JSON(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("connection_id", "user_id", name="uq_github_identity_connection_user"),
        sa.UniqueConstraint("connection_id", "provider_identity_hash", name="uq_github_identity_connection_hash"),
        sa.CheckConstraint("length(provider_identity_hash) = 64", name="ck_github_identity_hash_length"),
    )
    op.create_index("ix_github_user_identities_connection_id", "github_user_identities", ["connection_id"])
    op.create_index("ix_github_user_identities_user_id", "github_user_identities", ["user_id"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT 1 FROM github_user_identities LIMIT 1")):
        raise RuntimeError("Cannot downgrade while verified GitHub user identities exist.")
    op.drop_index("ix_github_user_identities_user_id", table_name="github_user_identities")
    op.drop_index("ix_github_user_identities_connection_id", table_name="github_user_identities")
    op.drop_table("github_user_identities")
