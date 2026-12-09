"""Persist model suggestions and explicit human review outcomes."""
from alembic import op
import sqlalchemy as sa

revision = '0042_ai_recommendations'
down_revision = '0041_strategic_risk_domains'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ai_recommendations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('conflict_id', sa.String(36), sa.ForeignKey('conflicts.id', ondelete='SET NULL'), nullable=True),
        sa.Column('analysis_run_id', sa.String(36), sa.ForeignKey('analysis_runs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('requirement_id', sa.String(36), sa.ForeignKey('requirements.id', ondelete='SET NULL'), nullable=True),
        sa.Column('source_fingerprint', sa.String(64), nullable=False),
        sa.Column('suggestion', sa.Text(), nullable=False), sa.Column('status', sa.String(16), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('conflict_id', name='uq_ai_recommendation_conflict'),
        sa.CheckConstraint("status IN ('proposed', 'accepted', 'rejected', 'implemented')", name='ck_ai_recommendation_status'),
        sa.CheckConstraint('version > 0', name='ck_ai_recommendation_version'))
    for column in ('workspace_id', 'project_id'):
        op.create_index(f'ix_ai_recommendations_{column}', 'ai_recommendations', [column])
    op.create_index('ix_ai_recommendation_scope', 'ai_recommendations', ['workspace_id', 'project_id', 'created_at', 'id'])
    op.create_table('ai_recommendation_reviews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('recommendation_id', sa.String(36), sa.ForeignKey('ai_recommendations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False), sa.Column('request_fingerprint', sa.String(64), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('decision', sa.String(16), nullable=False),
        sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('reviewer_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('reviewer_name', sa.String(160), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('recommendation_id', 'version', name='uq_ai_recommendation_review_version'),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_ai_recommendation_review_request'),
        sa.CheckConstraint("decision IN ('accepted', 'rejected', 'implemented')", name='ck_ai_recommendation_review_decision'),
        sa.CheckConstraint('version > 1', name='ck_ai_recommendation_review_version'))
    for column in ('workspace_id', 'project_id', 'recommendation_id'):
        op.create_index(f'ix_ai_recommendation_reviews_{column}', 'ai_recommendation_reviews', [column])
    op.create_index('ix_ai_recommendation_review_history', 'ai_recommendation_reviews', ['recommendation_id', 'version'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM ai_recommendations LIMIT 1')):
        raise RuntimeError('Cannot downgrade while recorded AI recommendations exist.')
    op.drop_table('ai_recommendation_reviews')
    op.drop_table('ai_recommendations')
