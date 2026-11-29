"""trading drawings

Trading-Bereich (Üben): trading_drawing (Zeichnungen im Chart-Arbeitsplatz, an waagerechten
Linien optional ein Kursalarm) und der Push-Schalter trading in push_subscription,
eingeschaltet wie die anderen. Nur eine neue Tabelle und eine neue Spalte.

Revision ID: 0021_trading_drawings
Revises: 0020_calendar
Create Date: 2026-11-30 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0021_trading_drawings'
down_revision = '0020_calendar'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'trading_drawing',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=40), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('points', sa.Text(), nullable=False),
        sa.Column('alert', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('alert_direction', sa.String(length=5), nullable=True),
        sa.Column('alert_triggered_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_trading_drawing_user_id', 'trading_drawing', ['user_id'])
    op.add_column('push_subscription', sa.Column('trading', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    with op.batch_alter_table('push_subscription') as batch_op:
        batch_op.drop_column('trading')
    op.drop_index('ix_trading_drawing_user_id', table_name='trading_drawing')
    op.drop_table('trading_drawing')
