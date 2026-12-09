"""Persist privacy-minimal model usage telemetry for completed responses."""

import sqlalchemy as sa
from alembic import op


revision = "0011_llm_usage_events"
down_revision = "0010_provider_identity_mappings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "llm_usage_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("usage_status", sa.String(length=24), server_default="unavailable", nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("provider_reported_cost", sa.Numeric(18, 8), nullable=True),
        sa.Column("provider_reported_currency", sa.String(length=3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("prompt_tokens IS NULL OR prompt_tokens >= 0", name="ck_llm_usage_prompt_tokens_nonnegative"),
        sa.CheckConstraint("completion_tokens IS NULL OR completion_tokens >= 0", name="ck_llm_usage_completion_tokens_nonnegative"),
        sa.CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_llm_usage_total_tokens_nonnegative"),
        sa.CheckConstraint("provider_reported_cost IS NULL OR provider_reported_cost >= 0", name="ck_llm_usage_cost_nonnegative"),
        sa.CheckConstraint(
            "(provider_reported_cost IS NULL AND provider_reported_currency IS NULL) OR "
            "(provider_reported_cost IS NOT NULL AND provider_reported_currency IS NOT NULL)",
            name="ck_llm_usage_cost_currency_pair",
        ),
    )
    op.create_index("ix_llm_usage_workspace_created", "llm_usage_events", ["workspace_id", "created_at"])
    op.create_index("ix_llm_usage_project_created", "llm_usage_events", ["project_id", "created_at"])
    op.create_index("ix_llm_usage_events_workspace_id", "llm_usage_events", ["workspace_id"])
    op.create_index("ix_llm_usage_events_project_id", "llm_usage_events", ["project_id"])
    op.create_index("ix_llm_usage_events_user_id", "llm_usage_events", ["user_id"])
    op.create_index("ix_llm_usage_events_purpose", "llm_usage_events", ["purpose"])
    op.create_index("ix_llm_usage_events_created_at", "llm_usage_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_llm_usage_events_created_at", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_events_purpose", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_events_user_id", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_events_project_id", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_events_workspace_id", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_project_created", table_name="llm_usage_events")
    op.drop_index("ix_llm_usage_workspace_created", table_name="llm_usage_events")
    op.drop_table("llm_usage_events")
