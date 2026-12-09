"""Persist versioned, manager-declared manual-effort baselines for automated activities."""
from alembic import op
import sqlalchemy as sa

revision = '0057_automation_baselines'
down_revision = '0056_stakeholder_signoffs'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('automation_baselines',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('approved_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_by_name', sa.String(160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'version', name='uq_automation_baseline_version'),
        sa.CheckConstraint('version > 0', name='ck_automation_baseline_version'))
    op.create_index('ix_automation_baselines_workspace_id', 'automation_baselines', ['workspace_id'])
    op.create_index('ix_automation_baselines_project_id', 'automation_baselines', ['project_id'])


def downgrade():
    op.drop_table('automation_baselines')
