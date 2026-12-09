"""Approved risk-ranking policies, owned risks and immutable reviews."""
from alembic import op
import sqlalchemy as sa

revision = '0038_risk_assessments'
down_revision = '0037_gate_overrides'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('risk_assessment_policies',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('name', sa.String(100), nullable=False),
        sa.Column('definition', sa.JSON(), nullable=False), sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('approved_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('approved_by_name', sa.String(160), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'version', name='uq_risk_assessment_policy_version'),
        sa.CheckConstraint('version > 0', name='ck_risk_assessment_policy_version'))
    op.create_table('risk_assessment_items',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False), sa.Column('request_fingerprint', sa.String(64), nullable=False),
        sa.Column('title', sa.String(180), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('source_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='SET NULL')),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('status', sa.String(16), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_risk_assessment_item_request'),
        sa.CheckConstraint("status IN ('open', 'closed')", name='ck_risk_assessment_item_status'),
        sa.CheckConstraint('version > 0', name='ck_risk_assessment_item_version'))
    op.create_table('risk_assessment_reviews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('risk_id', sa.String(36), sa.ForeignKey('risk_assessment_items.id', ondelete='CASCADE'), nullable=False),
        sa.Column('policy_id', sa.String(36), sa.ForeignKey('risk_assessment_policies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False), sa.Column('request_fingerprint', sa.String(64), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('owner_name', sa.String(160), nullable=False),
        sa.Column('source_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='SET NULL')),
        sa.Column('source_was_linked', sa.Boolean(), nullable=False),
        sa.Column('reviewed_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('reviewed_by_name', sa.String(160), nullable=False),
        sa.Column('impact', sa.Integer(), nullable=False), sa.Column('likelihood', sa.Integer(), nullable=False),
        sa.Column('score', sa.Integer(), nullable=False), sa.Column('band', sa.String(16), nullable=False),
        sa.Column('rationale', sa.Text(), nullable=False), sa.Column('mitigation_plan', sa.Text(), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_risk_assessment_review_request'),
        sa.UniqueConstraint('risk_id', 'version', name='uq_risk_assessment_review_version'),
        sa.CheckConstraint('version > 0', name='ck_risk_assessment_review_version'),
        sa.CheckConstraint('impact >= 1 AND impact <= 5 AND likelihood >= 1 AND likelihood <= 5', name='ck_risk_assessment_review_levels'),
        sa.CheckConstraint('score = impact * likelihood', name='ck_risk_assessment_review_score'),
        sa.CheckConstraint("band IN ('low', 'medium', 'high')", name='ck_risk_assessment_review_band'),
        sa.CheckConstraint('due_at >= created_at', name='ck_risk_assessment_review_due'))
    for table, fields in [('risk_assessment_policies', ['workspace_id', 'project_id']),
                          ('risk_assessment_items', ['workspace_id', 'project_id']),
                          ('risk_assessment_reviews', ['workspace_id', 'project_id', 'risk_id', 'policy_id'])]:
        for field in fields:
            op.create_index('ix_' + table + '_' + field, table, [field])
    op.create_index('ix_risk_assessment_item_scope', 'risk_assessment_items', ['workspace_id', 'project_id', 'created_at', 'id'])
    op.create_index('ix_risk_assessment_review_history', 'risk_assessment_reviews', ['risk_id', 'created_at', 'id'])


def downgrade():
    op.drop_table('risk_assessment_reviews')
    op.drop_table('risk_assessment_items')
    op.drop_table('risk_assessment_policies')
