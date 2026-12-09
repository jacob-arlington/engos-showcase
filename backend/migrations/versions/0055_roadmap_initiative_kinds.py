"""Type roadmap initiatives and record measured transformation outcomes."""
from alembic import op
import sqlalchemy as sa

revision = '0055_roadmap_initiative_kinds'
down_revision = '0054_ci_policies'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('roadmap_initiatives') as batch:
        batch.add_column(sa.Column('kind', sa.String(24), nullable=False, server_default='product'))
        batch.add_column(sa.Column('outcome_metric', sa.String(120), nullable=True))
        batch.add_column(sa.Column('outcome_unit', sa.String(24), nullable=True))
        batch.add_column(sa.Column('baseline_value', sa.Float(), nullable=True))
        batch.add_column(sa.Column('target_value', sa.Float(), nullable=True))
        batch.add_column(sa.Column('actual_value', sa.Float(), nullable=True))
        batch.create_check_constraint('ck_roadmap_initiative_kind', "kind IN ('product', 'digital_transformation')")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT 1 FROM roadmap_initiatives WHERE kind <> 'product' LIMIT 1")):
        raise RuntimeError('Cannot downgrade while digital-transformation initiatives exist.')
    with op.batch_alter_table('roadmap_initiatives') as batch:
        batch.drop_constraint('ck_roadmap_initiative_kind', type_='check')
        for column in ['actual_value', 'target_value', 'baseline_value', 'outcome_unit', 'outcome_metric', 'kind']:
            batch.drop_column(column)
