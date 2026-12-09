"""Persist explicit sprint-item to requirement associations."""
from alembic import op
import sqlalchemy as sa

revision = '0047_sprint_qa_item_links'
down_revision = '0046_sprint_qa_evidence'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_qa_item_requirement_links',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('policy_id', sa.String(36), sa.ForeignKey('sprint_qa_policies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('item_id', sa.String(255), nullable=False),
        sa.Column('requirement_id', sa.String(36), sa.ForeignKey('requirements.id', ondelete='CASCADE'), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('policy_id', 'item_id', 'requirement_id', name='uq_sprint_qa_item_requirement'))
    for column in ('workspace_id', 'project_id', 'policy_id'):
        op.create_index(f'ix_sprint_qa_item_requirement_links_{column}', 'sprint_qa_item_requirement_links', [column])
    op.create_index('ix_sprint_qa_item_requirement_project', 'sprint_qa_item_requirement_links', ['workspace_id', 'project_id', 'policy_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_item_requirement_links LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint QA item mappings exist.')
    op.drop_table('sprint_qa_item_requirement_links')
