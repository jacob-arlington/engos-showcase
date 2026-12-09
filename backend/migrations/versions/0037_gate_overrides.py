"""Explicit scoped waiver policies, independent decisions and immutable event versions."""
from alembic import op
import sqlalchemy as sa

revision='0037_gate_overrides'
down_revision='0036_confidence_rubrics'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('gate_override_policies',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('name',sa.String(100),nullable=False),
        sa.Column('definition',sa.JSON(),nullable=False),sa.Column('gates_snapshot',sa.JSON(),nullable=False),sa.Column('gate_policy_fingerprint',sa.String(64),nullable=False),
        sa.Column('rationale',sa.Text(),nullable=False),
        sa.Column('approved_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('approved_by_name',sa.String(160),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','version',name='uq_gate_override_policy_version'),
        sa.CheckConstraint('version > 0',name='ck_gate_override_policy_version'))
    op.create_table('gate_overrides',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE'),nullable=False),
        sa.Column('policy_id',sa.String(36),sa.ForeignKey('gate_override_policies.id',ondelete='CASCADE'),nullable=False),
        sa.Column('request_id',sa.String(36),nullable=False),
        sa.Column('requested_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('reviewer_id',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('gate_fingerprint',sa.String(64),nullable=False),sa.Column('rule_fingerprint',sa.String(64),nullable=False),
        sa.Column('source_fingerprint',sa.String(64),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('release_reference',sa.String(180),nullable=False),sa.Column('target_environment',sa.String(120),nullable=False),
        sa.Column('rationale',sa.Text(),nullable=False),sa.Column('compensating_controls',sa.Text(),nullable=False),
        sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('status',sa.String(16),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('open_key',sa.String(64)),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('project_id','request_id',name='uq_gate_override_request'),
        sa.UniqueConstraint('project_id','open_key',name='uq_gate_override_open'),
        sa.CheckConstraint("status IN ('pending','approved','rejected','revoked','cancelled')",name='ck_gate_override_status'),
        sa.CheckConstraint('version > 0',name='ck_gate_override_version'),
        sa.CheckConstraint('expires_at > created_at',name='ck_gate_override_expiry'),
        sa.CheckConstraint('requested_by <> reviewer_id',name='ck_gate_override_independence'))
    op.create_table('gate_override_events',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('override_id',sa.String(36),sa.ForeignKey('gate_overrides.id',ondelete='CASCADE'),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('actor_id',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('actor_name',sa.String(160),nullable=False),sa.Column('action',sa.String(16),nullable=False),
        sa.Column('note',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('override_id','version',name='uq_gate_override_event_version'))
    for table,fields in [('gate_override_policies',['workspace_id','project_id']),('gate_overrides',['workspace_id','project_id','policy_id']),('gate_override_events',['override_id'])]:
        for field in fields:op.create_index('ix_'+table+'_'+field,table,[field])
    op.create_index('ix_gate_override_history','gate_overrides',['workspace_id','project_id','created_at','id'])


def downgrade():
    op.drop_table('gate_override_events')
    op.drop_table('gate_overrides')
    op.drop_table('gate_override_policies')
