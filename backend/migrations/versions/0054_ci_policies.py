"""Persist approved, versioned project CI policies."""
from alembic import op
import sqlalchemy as sa

revision = '0054_ci_policies'
down_revision = '0053_github_user_identities'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ci_policies',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('name', sa.String(100), nullable=False),
        sa.Column('rationale', sa.Text(), nullable=False), sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('approved_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_by_name', sa.String(160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'version', name='uq_ci_policy_version'),
        sa.CheckConstraint('version > 0', name='ck_ci_policy_version'))
    op.create_index('ix_ci_policies_workspace_id', 'ci_policies', ['workspace_id'])
    op.create_index('ix_ci_policies_project_id', 'ci_policies', ['project_id'])


def downgrade():
    op.drop_table('ci_policies')
