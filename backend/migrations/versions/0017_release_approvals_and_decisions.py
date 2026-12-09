"""Persist assigned release approvals and accountable decisions."""

from alembic import op
import sqlalchemy as sa


revision = "0017_release_governance"
down_revision = "0016_provider_evidence_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "release_approvals",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_reference", sa.String(length=180), nullable=False),
        sa.Column("gate_name", sa.String(length=160), nullable=False),
        sa.Column("approver_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("request_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("decision_comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'canceled')", name="ck_release_approval_status"),
    )
    op.create_index("ix_release_approvals_workspace_id", "release_approvals", ["workspace_id"])
    op.create_index("ix_release_approvals_project_id", "release_approvals", ["project_id"])
    op.create_index("ix_release_approvals_approver_user_id", "release_approvals", ["approver_user_id"])
    op.create_index("ix_release_approvals_requested_by_user_id", "release_approvals", ["requested_by_user_id"])
    op.create_index("ix_release_approvals_due_at", "release_approvals", ["due_at"])
    op.create_index("ix_release_approvals_status", "release_approvals", ["status"])
    op.create_index("ix_release_approvals_created_at", "release_approvals", ["created_at"])
    op.create_index("ix_release_approvals_project_status_due", "release_approvals", ["project_id", "status", "due_at"])
    op.create_index("ix_release_approvals_project_release", "release_approvals", ["project_id", "release_reference"])
    op.create_index(
        "uq_release_approval_pending_assignment",
        "release_approvals",
        ["project_id", sa.text("lower(release_reference)"), sa.text("lower(gate_name)"), "approver_user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )

    op.create_table(
        "release_decisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("workspace_id", sa.String(length=36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_reference", sa.String(length=180), nullable=False),
        sa.Column("decision", sa.String(length=12), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("recorded_by_user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decision IN ('go', 'no_go', 'hold')", name="ck_release_decision_value"),
    )
    op.create_index("ix_release_decisions_workspace_id", "release_decisions", ["workspace_id"])
    op.create_index("ix_release_decisions_project_id", "release_decisions", ["project_id"])
    op.create_index("ix_release_decisions_recorded_by_user_id", "release_decisions", ["recorded_by_user_id"])
    op.create_index("ix_release_decisions_decided_at", "release_decisions", ["decided_at"])
    op.create_index("ix_release_decisions_project_recorded", "release_decisions", ["project_id", "decided_at"])
    op.create_index("ix_release_decisions_workspace_recorded", "release_decisions", ["workspace_id", "decided_at"])
    op.create_index("ix_release_decisions_project_release", "release_decisions", ["project_id", "release_reference"])


def downgrade() -> None:
    op.drop_table("release_decisions")
    op.drop_table("release_approvals")
