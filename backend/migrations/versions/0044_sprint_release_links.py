"""Persist explicit project-scoped links between imported sprints and releases."""
from alembic import op
import sqlalchemy as sa

revision = '0044_sprint_release_links'
down_revision = '0043_sprint_recommendations'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_release_links',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sprint_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='CASCADE'), nullable=False),
        sa.Column('release_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'sprint_record_id', 'release_record_id', name='uq_sprint_release_pair'),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_sprint_release_request'))
    for column in ('workspace_id', 'project_id'):
        op.create_index(f'ix_sprint_release_links_{column}', 'sprint_release_links', [column])
    op.create_index('ix_sprint_release_scope', 'sprint_release_links', ['workspace_id', 'project_id', 'created_at'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_release_links LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint-to-release links exist.')
    op.drop_table('sprint_release_links')
