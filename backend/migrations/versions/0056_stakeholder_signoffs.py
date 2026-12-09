"""Persist requirement sign-offs requested from named stakeholders."""
from alembic import op
import sqlalchemy as sa

revision = '0056_stakeholder_signoffs'
down_revision = '0055_roadmap_initiative_kinds'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('stakeholder_signoffs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('workspace_id', sa.String(36), sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('requirement_id', sa.String(36), sa.ForeignKey('requirements.id', ondelete='CASCADE'), nullable=False),
        sa.Column('stakeholder_user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('requested_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('due_on', sa.Date(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('decision_note', sa.Text(), nullable=False, server_default=''),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('requirement_id', 'stakeholder_user_id', name='uq_stakeholder_signoff_requirement_person'),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'withdrawn')", name='ck_stakeholder_signoff_status'),
        sa.CheckConstraint('version > 0', name='ck_stakeholder_signoff_version'))
    for column in ['workspace_id', 'project_id', 'requirement_id', 'stakeholder_user_id']:
        op.create_index(f'ix_stakeholder_signoffs_{column}', 'stakeholder_signoffs', [column])


def downgrade():
    op.drop_table('stakeholder_signoffs')
