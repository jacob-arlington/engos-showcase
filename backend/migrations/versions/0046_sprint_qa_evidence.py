"""Persist explicit associations between sprint policies and project evidence."""
from alembic import op
import sqlalchemy as sa

revision = '0046_sprint_qa_evidence'
down_revision = '0045_sprint_qa_policies'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('sprint_qa_evidence_links',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('policy_id', sa.String(36), sa.ForeignKey('sprint_qa_policies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('evidence_kind', sa.String(32), nullable=False),
        sa.Column('evidence_key', sa.String(80), nullable=False),
        sa.Column('artifact_id', sa.String(36), sa.ForeignKey('evidence_artifacts.id', ondelete='CASCADE'), nullable=True),
        sa.Column('provider_record_id', sa.String(36), sa.ForeignKey('source_records.id', ondelete='CASCADE'), nullable=True),
        sa.Column('requirement_id', sa.String(36), sa.ForeignKey('requirements.id', ondelete='CASCADE'), nullable=True),
        sa.Column('uat_session_id', sa.String(36), sa.ForeignKey('uat_sessions.id', ondelete='CASCADE'), nullable=True),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('policy_id', 'evidence_key', name='uq_sprint_qa_evidence_key'),
        sa.CheckConstraint(
            "(evidence_kind IN ('test_upload', 'security_upload', 'compliance_upload') AND artifact_id IS NOT NULL AND provider_record_id IS NULL AND requirement_id IS NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind IN ('test_provider', 'security_provider') AND artifact_id IS NULL AND provider_record_id IS NOT NULL AND requirement_id IS NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind = 'requirement' AND artifact_id IS NULL AND provider_record_id IS NULL AND requirement_id IS NOT NULL AND uat_session_id IS NULL) OR "
            "(evidence_kind = 'uat' AND artifact_id IS NULL AND provider_record_id IS NULL AND requirement_id IS NULL AND uat_session_id IS NOT NULL)",
            name='ck_sprint_qa_evidence_target'))
    for column in ('workspace_id', 'project_id', 'policy_id'):
        op.create_index(f'ix_sprint_qa_evidence_links_{column}', 'sprint_qa_evidence_links', [column])
    op.create_index('ix_sprint_qa_evidence_project', 'sprint_qa_evidence_links', ['workspace_id', 'project_id', 'policy_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_evidence_links LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint QA evidence links exist.')
    op.drop_table('sprint_qa_evidence_links')
