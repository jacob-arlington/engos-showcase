"""Record when a release approval or decision rests on single-owner self-approval."""
from alembic import op
import sqlalchemy as sa

revision = '0058_single_owner_approval'
down_revision = '0057_automation_baselines'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('release_approvals', sa.Column(
        'self_approval_single_owner', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('release_decisions', sa.Column(
        'single_owner_self_approval', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('release_decisions', 'single_owner_self_approval')
    op.drop_column('release_approvals', 'self_approval_single_owner')
