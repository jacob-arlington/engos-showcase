"""Private saved evidence summaries and recurring snapshot schedules."""
from alembic import op
import sqlalchemy as sa
revision='0034_evidence_reports'
down_revision='0033_product_roadmap'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('evidence_report_schedules',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE')),
        sa.Column('request_id',sa.String(36),nullable=False),
        sa.Column('created_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('title',sa.String(180),nullable=False),sa.Column('note',sa.Text(),nullable=False),
        sa.Column('cadence',sa.String(16),nullable=False),sa.Column('status',sa.String(16),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('next_run_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('retry_after',sa.DateTime(timezone=True)),sa.Column('last_run_at',sa.DateTime(timezone=True)),
        sa.Column('last_error',sa.String(64)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('workspace_id','request_id',name='uq_report_schedule_request'),
        sa.CheckConstraint("status IN ('active', 'paused')",name='ck_report_schedule_status'),
        sa.CheckConstraint("cadence IN ('daily', 'weekly')",name='ck_report_schedule_cadence'),
        sa.CheckConstraint('version > 0',name='ck_report_schedule_version'))
    for column in ['workspace_id','project_id','next_run_at']:
        op.create_index('ix_evidence_report_schedules_'+column,'evidence_report_schedules',[column])
    op.create_table('evidence_reports',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id',ondelete='CASCADE'),nullable=False),
        sa.Column('project_id',sa.String(36),sa.ForeignKey('projects.id',ondelete='CASCADE')),
        sa.Column('request_id',sa.String(36)),sa.Column('created_by',sa.String(36),sa.ForeignKey('users.id',ondelete='SET NULL')),
        sa.Column('schedule_id',sa.String(36),sa.ForeignKey('evidence_report_schedules.id',ondelete='SET NULL')),
        sa.Column('scheduled_for',sa.DateTime(timezone=True)),sa.Column('title',sa.String(180),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('workspace_id','request_id',name='uq_evidence_report_request'),
        sa.UniqueConstraint('schedule_id','scheduled_for',name='uq_evidence_report_schedule_slot'))
    op.create_index('ix_evidence_reports_workspace_id','evidence_reports',['workspace_id'])
    op.create_index('ix_evidence_reports_project_id','evidence_reports',['project_id'])
    op.create_index('ix_evidence_report_scope_created','evidence_reports',['workspace_id','project_id','created_at','id'])


def downgrade():
    op.drop_table('evidence_reports')
    op.drop_table('evidence_report_schedules')
