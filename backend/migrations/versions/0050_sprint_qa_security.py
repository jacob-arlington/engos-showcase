"""Record the explicitly reviewed sprint security-finding scope."""
from alembic import op
import sqlalchemy as sa

revision = '0050_sprint_qa_security'
down_revision = '0049_sprint_qa_acceptance'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_qa_security_declarations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('policy_id', sa.String(36), sa.ForeignKey('sprint_qa_policies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('declared_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('declared_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('policy_id', name='uq_sprint_qa_security_policy'))
    for column in ('workspace_id', 'project_id', 'policy_id'):
        op.create_index(f'ix_sprint_qa_security_declarations_{column}', 'sprint_qa_security_declarations', [column])
    op.create_index('ix_sprint_qa_security_project', 'sprint_qa_security_declarations', ['workspace_id', 'project_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_security_declarations LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint QA security declarations exist.')
    op.drop_table('sprint_qa_security_declarations')
