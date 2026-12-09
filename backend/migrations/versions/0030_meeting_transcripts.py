"""Persist project-scoped transcripts, proposed signals and explicit links."""
from alembic import op
import sqlalchemy as sa

revision = "0030_meeting_transcripts"
down_revision = "0029_platform_credential_configs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("meeting_transcripts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uploaded_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("filename", sa.String(180), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("transcript", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempt_id", sa.String(36)),
        sa.Column("route_fingerprint", sa.String(64)),
        sa.Column("requested_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "sha256", name="uq_meeting_transcript_content"),
        sa.CheckConstraint("status IN ('uploaded', 'queued', 'running', 'completed', 'failed')", name="ck_meeting_transcript_status"))
    op.create_index("ix_meeting_transcript_scope_created", "meeting_transcripts", ["project_id", "created_at", "id"])
    op.create_table("meeting_signal_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("transcript_id", sa.String(36), sa.ForeignKey("meeting_transcripts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("signal_id", sa.String(64), nullable=False),
        sa.Column("requirement_id", sa.String(36), sa.ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("transcript_id", "signal_id", "requirement_id", name="uq_meeting_signal_requirement"))
    op.create_index("ix_meeting_signal_links_transcript_id", "meeting_signal_links", ["transcript_id"])
    op.drop_constraint("ck_agent_task_run_type", "agent_task_runs", type_="check")
    op.create_check_constraint("ck_agent_task_run_type", "agent_task_runs", "task_type IN ('ri_analysis', 'automation_generation', 'meeting_extraction')")


def downgrade():
    # Refuse to discard telemetry implicitly; an operator must handle new task rows first.
    op.drop_constraint("ck_agent_task_run_type", "agent_task_runs", type_="check")
    op.create_check_constraint("ck_agent_task_run_type", "agent_task_runs", "task_type IN ('ri_analysis', 'automation_generation')")
    op.drop_table("meeting_signal_links")
    op.drop_table("meeting_transcripts")
