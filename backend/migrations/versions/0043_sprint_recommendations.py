"""Bind sprint recommendations to their selected provider evidence."""
from alembic import op
import sqlalchemy as sa

revision = '0043_sprint_recommendations'
down_revision = '0042_ai_recommendations'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('ai_recommendations', sa.Column('sprint_source', sa.JSON(), nullable=True))

def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM ai_recommendations WHERE sprint_source IS NOT NULL LIMIT 1')):
        raise RuntimeError('Cannot downgrade while sprint recommendations exist.')
    op.drop_column('ai_recommendations', 'sprint_source')
