"""Persist independently reviewed exception records without granting gate bypass."""
from alembic import op
import sqlalchemy as sa

revision = '0032_policy_exceptions'
down_revision = '0031_release_reviews'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('policy_exceptions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False),
        sa.Column('requested_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('approver_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('policy_fingerprint', sa.String(64), nullable=False),
        sa.Column('policy_snapshot', sa.JSON(), nullable=False),
        sa.Column('release_reference', sa.String(180)),
        sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('decision_note', sa.Text(), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('revocation_note', sa.Text(), nullable=False),
        sa.Column('revoked_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_policy_exception_request'),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'revoked')", name='ck_policy_exception_status'),
        sa.CheckConstraint('expires_at > created_at', name='ck_policy_exception_expiry'),
        sa.CheckConstraint('requested_by <> approver_id', name='ck_policy_exception_requester_independence'),
        sa.CheckConstraint('owner_id <> approver_id', name='ck_policy_exception_owner_independence'))
    op.create_index('ix_policy_exceptions_workspace_id', 'policy_exceptions', ['workspace_id'])
    op.create_index('ix_policy_exceptions_project_id', 'policy_exceptions', ['project_id'])
    op.create_index('ix_policy_exceptions_scope_created', 'policy_exceptions', ['project_id', 'created_at', 'id'])


def downgrade():
    op.drop_table('policy_exceptions')
