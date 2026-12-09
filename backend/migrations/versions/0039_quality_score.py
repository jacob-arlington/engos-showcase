"""Persist approved quality-score policies and immutable evaluations."""
from alembic import op
import sqlalchemy as sa

revision = '0039_quality_score'
down_revision = '0038_risk_assessments'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('quality_score_policies',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('name',sa.String(100),nullable=False),
        sa.Column('rationale',sa.Text(),nullable=False),sa.Column('definition',sa.JSON(),nullable=False),
        sa.Column('approved_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL'),nullable=True),
        sa.Column('approved_by_name',sa.String(160),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','version',name='uq_quality_score_policy_version'),
        sa.CheckConstraint('version > 0',name='ck_quality_score_policy_version'))
    op.create_table('quality_score_evaluations',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('policy_id',sa.String(36),sa.ForeignKey('quality_score_policies.id',ondelete='CASCADE'),nullable=False),
        sa.Column('request_id',sa.String(36),nullable=False),sa.Column('request_fingerprint',sa.String(64),nullable=False),
        sa.Column('source_fingerprint',sa.String(64),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('recorded_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL'),nullable=True),
        sa.Column('recorded_by_name',sa.String(160),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','request_id',name='uq_quality_score_evaluation_request'))
    for table,columns in [('quality_score_policies',['workspace_id','project_id']),
                          ('quality_score_evaluations',['workspace_id','project_id','policy_id'])]:
        for column in columns:op.create_index(f'ix_{table}_{column}',table,[column])
    op.create_index('ix_quality_score_evaluation_history','quality_score_evaluations',['project_id','created_at','id'])


def downgrade():
    op.drop_table('quality_score_evaluations')
    op.drop_table('quality_score_policies')
