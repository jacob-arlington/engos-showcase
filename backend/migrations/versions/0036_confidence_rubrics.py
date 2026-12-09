"""Immutable project evidence rubrics and observed evaluations."""
from alembic import op
import sqlalchemy as sa

revision = '0036_confidence_rubrics'
down_revision = '0035_handoff_reviews'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('confidence_rubrics',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('name',sa.String(100),nullable=False),
        sa.Column('definition',sa.JSON(),nullable=False),sa.Column('rationale',sa.Text(),nullable=False),
        sa.Column('approved_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('approved_by_name',sa.String(160),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','version',name='uq_confidence_rubric_version'),sa.CheckConstraint('version > 0',name='ck_confidence_rubric_version'))
    for field in ['workspace_id','project_id']:op.create_index('ix_confidence_rubrics_'+field,'confidence_rubrics',[field])
    op.create_table('confidence_evaluations',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('rubric_id',sa.String(36),sa.ForeignKey('confidence_rubrics.id',ondelete='CASCADE'),nullable=False),
        sa.Column('request_id',sa.String(36),nullable=False),sa.Column('source_fingerprint',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('recorded_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('recorded_by_name',sa.String(160),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','request_id',name='uq_confidence_evaluation_request'))
    for field in ['workspace_id','project_id','rubric_id']:op.create_index('ix_confidence_evaluations_'+field,'confidence_evaluations',[field])
    op.create_index('ix_confidence_evaluation_history','confidence_evaluations',['project_id','created_at','id'])


def downgrade():
    op.drop_table('confidence_evaluations')
    op.drop_table('confidence_rubrics')
