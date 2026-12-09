"""Allow an explicit complete-scope assertion for reviewed GitHub findings."""
from alembic import op
import sqlalchemy as sa

revision = '0052_sprint_qa_complete_scope'
down_revision = '0051_sprint_qa_compliance'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('sprint_qa_security_declarations',
                  sa.Column('complete_scope', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT 1 FROM sprint_qa_security_declarations WHERE complete_scope = true LIMIT 1')):
        raise RuntimeError('Cannot downgrade while complete sprint security scopes exist.')
    with op.batch_alter_table('sprint_qa_security_declarations') as batch:
        batch.drop_column('complete_scope')
