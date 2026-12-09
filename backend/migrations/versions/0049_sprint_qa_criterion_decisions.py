"""Store explicit sprint-bound delivery acceptance decisions."""
from alembic import op
import sqlalchemy as sa

revision = '0049_sprint_qa_acceptance'
down_revision = '0048_sprint_qa_test_set'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_qa_criterion_decisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('policy_id', sa.String(36), sa.ForeignKey('sprint_qa_policies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('criterion_id', sa.String(36), sa.ForeignKey('acceptance_criteria.id', ondelete='CASCADE'), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('decision', sa.String(24), nullable=False),
        sa.Column('decided_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('policy_id', 'criterion_id', name='uq_sprint_qa_criterion_decision'),
        sa.CheckConstraint("decision IN ('accepted', 'not_accepted')", name='ck_sprint_qa_criterion_decision'))
    for column in ('workspace_id', 'project_id', 'policy_id', 'criterion_id'):
        op.create_index(f'ix_sprint_qa_criterion_decisions_{column}', 'sprint_qa_criterion_decisions', [column])
    op.create_index('ix_sprint_qa_criterion_decision_project', 'sprint_qa_criterion_decisions', ['workspace_id', 'project_id', 'policy_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_criterion_decisions LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint QA criterion decisions exist.')
    op.drop_table('sprint_qa_criterion_decisions')
