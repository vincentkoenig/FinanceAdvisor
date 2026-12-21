"""import plans and asset logos

savings_plan.via_import: Der Sparplan läuft beim Broker, seine Käufe kommen nur über den Import.
asset_logo: zwischengespeicherte Logos der Assets.

Revision ID: 0026_plans_and_logos
Revises: 0025_payee_names
Create Date: 2026-12-21 19:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0026_plans_and_logos'
down_revision = '0025_payee_names'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('savings_plan', sa.Column('via_import', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'asset_logo',
        sa.Column('symbol', sa.String(length=30), nullable=False),
        sa.Column('image', sa.LargeBinary(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('symbol'),
    )


def downgrade():
    op.drop_table('asset_logo')
    with op.batch_alter_table('savings_plan') as batch_op:
        batch_op.drop_column('via_import')
