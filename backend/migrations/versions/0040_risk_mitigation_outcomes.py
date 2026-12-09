"""Record dated mitigation actions and observed outcomes against risk reviews."""
from alembic import op
import sqlalchemy as sa

revision = '0040_risk_mitigation_outcomes'
down_revision = '0039_quality_score'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('risk_mitigation_outcomes',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('risk_id', sa.String(36), sa.ForeignKey('risk_assessment_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('before_review_id', sa.String(36), sa.ForeignKey('risk_assessment_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('after_review_id', sa.String(36), sa.ForeignKey('risk_assessment_reviews.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='SET NULL'), nullable=True),
        sa.Column('request_id', sa.String(36), nullable=False), sa.Column('request_fingerprint', sa.String(64), nullable=False),
        sa.Column('action', sa.Text(), nullable=False), sa.Column('action_completed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('outcome', sa.Text(), nullable=False), sa.Column('outcome_observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('recorded_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('recorded_by_name', sa.String(160), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_risk_mitigation_request'),
        sa.UniqueConstraint('risk_id', 'after_review_id', name='uq_risk_mitigation_after_review'))
    for column in ('workspace_id', 'project_id', 'risk_id'):
        op.create_index(f'ix_risk_mitigation_outcomes_{column}', 'risk_mitigation_outcomes', [column])
    op.create_index('ix_risk_mitigation_history', 'risk_mitigation_outcomes', ['project_id', 'created_at', 'id'])


def downgrade():
    op.drop_table('risk_mitigation_outcomes')
