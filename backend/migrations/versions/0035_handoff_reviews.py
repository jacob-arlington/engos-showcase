"""Assigned source-backed QA handoff review requests and recorded transitions."""
from alembic import op
import sqlalchemy as sa

revision = '0035_handoff_reviews'
down_revision = '0034_evidence_reports'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('handoff_reviews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False),
        sa.Column('requested_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('reviewer_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('source_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='SET NULL')),
        sa.Column('source_fingerprint', sa.String(64), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False), sa.Column('status', sa.String(16), nullable=False),
        sa.Column('open_key', sa.String(80)), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_handoff_review_request'),
        sa.UniqueConstraint('project_id', 'open_key', name='uq_handoff_review_open'),
        sa.CheckConstraint("status IN ('pending','paused','accepted','returned','cancelled')", name='ck_handoff_review_status'),
        sa.CheckConstraint('version > 0', name='ck_handoff_review_version'),
        sa.CheckConstraint('requested_by <> reviewer_id', name='ck_handoff_review_independence'))
    op.create_index('ix_handoff_reviews_workspace_id', 'handoff_reviews', ['workspace_id'])
    op.create_index('ix_handoff_reviews_project_id', 'handoff_reviews', ['project_id'])
    op.create_index('ix_handoff_review_scope_created', 'handoff_reviews', ['workspace_id', 'project_id', 'created_at', 'id'])
    op.create_table('handoff_review_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('review_id', sa.String(36), sa.ForeignKey('handoff_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('actor_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('actor_name', sa.String(255), nullable=False), sa.Column('action', sa.String(16), nullable=False),
        sa.Column('note', sa.Text(), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('review_id', 'version', name='uq_handoff_review_event_version'))
    op.create_index('ix_handoff_review_events_review_id', 'handoff_review_events', ['review_id'])


def downgrade():
    op.drop_table('handoff_review_events')
    op.drop_table('handoff_reviews')
