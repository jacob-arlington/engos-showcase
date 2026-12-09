"""Separate strategic policies and risks without reclassifying existing records."""
from alembic import op
import sqlalchemy as sa

revision = '0041_strategic_risk_domains'
down_revision = '0040_risk_mitigation_outcomes'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('risk_assessment_policies') as batch:
        batch.add_column(sa.Column('domain', sa.String(16), nullable=False, server_default='general'))
        batch.create_check_constraint('ck_risk_assessment_policy_domain', "domain IN ('general', 'strategic')")
        batch.drop_constraint('uq_risk_assessment_policy_version', type_='unique')
        batch.create_unique_constraint('uq_risk_assessment_policy_domain_version', ['project_id', 'domain', 'version'])
    with op.batch_alter_table('risk_assessment_items') as batch:
        batch.add_column(sa.Column('domain', sa.String(16), nullable=False, server_default='general'))
        batch.create_check_constraint('ck_risk_assessment_item_domain', "domain IN ('general', 'strategic')")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT 1 FROM risk_assessment_policies WHERE domain <> 'general' LIMIT 1")) or connection.scalar(
            sa.text("SELECT 1 FROM risk_assessment_items WHERE domain <> 'general' LIMIT 1")):
        raise RuntimeError('Cannot downgrade while strategic risk records exist.')
    with op.batch_alter_table('risk_assessment_items') as batch:
        batch.drop_constraint('ck_risk_assessment_item_domain', type_='check')
        batch.drop_column('domain')
    with op.batch_alter_table('risk_assessment_policies') as batch:
        batch.drop_constraint('uq_risk_assessment_policy_domain_version', type_='unique')
        batch.create_unique_constraint('uq_risk_assessment_policy_version', ['project_id', 'version'])
        batch.drop_constraint('ck_risk_assessment_policy_domain', type_='check')
        batch.drop_column('domain')
