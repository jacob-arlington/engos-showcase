"""Persist typed product initiatives and their append-only revisions."""
from alembic import op
import sqlalchemy as sa

revision = '0033_product_roadmap'
down_revision = '0032_policy_exceptions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('roadmap_initiatives',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('title', sa.String(180), nullable=False),
        sa.Column('strategic_outcome', sa.Text(), nullable=False),
        sa.Column('outcome_reference', sa.String(2000), nullable=False),
        sa.Column('priority', sa.String(16), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('target_start', sa.Date(), nullable=False),
        sa.Column('target_end', sa.Date(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_roadmap_initiative_request'),
        sa.CheckConstraint("status IN ('planned', 'active', 'completed', 'cancelled')", name='ck_roadmap_initiative_status'),
        sa.CheckConstraint("priority IN ('critical', 'high', 'medium', 'low')", name='ck_roadmap_initiative_priority'),
        sa.CheckConstraint('target_end >= target_start', name='ck_roadmap_initiative_dates'),
        sa.CheckConstraint('version > 0 AND position >= 0', name='ck_roadmap_initiative_version_position'))
    op.create_index('ix_roadmap_initiatives_workspace_id', 'roadmap_initiatives', ['workspace_id'])
    op.create_index('ix_roadmap_initiatives_project_id', 'roadmap_initiatives', ['project_id'])
    op.create_table('roadmap_revisions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('initiative_id', sa.String(36), sa.ForeignKey('roadmap_initiatives.id', ondelete='CASCADE'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('changed_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('initiative_id', 'version', name='uq_roadmap_revision_version'))
    op.create_index('ix_roadmap_revisions_initiative_id', 'roadmap_revisions', ['initiative_id'])


def downgrade():
    op.drop_table('roadmap_revisions')
    op.drop_table('roadmap_initiatives')
