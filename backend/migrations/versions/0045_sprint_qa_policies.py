"""Persist explicitly configured QA criteria for a specific provider sprint."""
from alembic import op
import sqlalchemy as sa

revision = '0045_sprint_qa_policies'
down_revision = '0044_sprint_release_links'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_qa_policies',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sprint_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='CASCADE'), nullable=False),
        sa.Column('criteria', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'sprint_record_id', name='uq_sprint_qa_policy_scope'),
        sa.CheckConstraint('version >= 1', name='ck_sprint_qa_policy_version'))
    for column in ('workspace_id', 'project_id'):
        op.create_index(f'ix_sprint_qa_policies_{column}', 'sprint_qa_policies', [column])
    op.create_index('ix_sprint_qa_policy_project', 'sprint_qa_policies', ['workspace_id', 'project_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_policies LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint QA policies exist.')
    op.drop_table('sprint_qa_policies')
