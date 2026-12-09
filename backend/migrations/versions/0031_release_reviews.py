"""Persist append-only post-release observations, separate from release approval."""
from alembic import op
import sqlalchemy as sa

revision="0031_release_reviews"
down_revision="0030_meeting_transcripts"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('release_reviews',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('created_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('request_id',sa.String(36),nullable=False),
        sa.Column('source_record_id',sa.String(36),nullable=False),
        sa.Column('source_fingerprint',sa.String(64),nullable=False),
        sa.Column('release_snapshot',sa.JSON(),nullable=False),
        sa.Column('window_start',sa.DateTime(timezone=True),nullable=False),
        sa.Column('window_end',sa.DateTime(timezone=True),nullable=False),
        sa.Column('outcome',sa.String(16),nullable=False),
        sa.Column('summary',sa.Text(),nullable=False),
        sa.Column('follow_up',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','request_id',name='uq_release_review_request'),
        sa.CheckConstraint("outcome IN ('no_follow_up', 'follow_up')",name='ck_release_review_outcome'),
        sa.CheckConstraint('window_end > window_start',name='ck_release_review_window'))
    op.create_index('ix_release_reviews_workspace_id','release_reviews',['workspace_id'])
    op.create_index('ix_release_reviews_project_id','release_reviews',['project_id'])
    op.create_index('ix_release_reviews_scope_created','release_reviews',['project_id','created_at','id'])

def downgrade():
    op.drop_table('release_reviews')
