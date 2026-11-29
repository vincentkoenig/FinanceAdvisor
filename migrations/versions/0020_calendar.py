"""calendar

Termine: asset_event (nächste Quartalszahlen und Ex-Dividenden-Tag je Wert) und market_event
(Zinsentscheide von Fed und EZB), beide jede Nacht neu geholt. push_subscription bekommt den
Schalter earnings ("Quartalszahlen morgen"), eingeschaltet wie die anderen. Nur neue Tabellen
und eine neue Spalte, an bestehenden Daten ändert sich nichts.

Revision ID: 0020_calendar
Revises: 0019_savings_goals
Create Date: 2026-11-29 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0020_calendar'
down_revision = '0019_savings_goals'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'asset_event',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('asset_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('eps_estimate', sa.Float(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['asset_id'], ['asset.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('asset_id', 'kind'),
    )
    op.create_table(
        'market_event',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', 'date'),
    )
    op.add_column('push_subscription', sa.Column('earnings', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    with op.batch_alter_table('push_subscription') as batch_op:
        batch_op.drop_column('earnings')
    op.drop_table('market_event')
    op.drop_table('asset_event')
