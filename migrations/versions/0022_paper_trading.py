"""paper trading

Probehandel mit Spielgeld: paper_account, paper_order, paper_position und paper_trade. Nur neue
Tabellen, strikt getrennt vom echten Depot; an bestehenden Daten ändert sich nichts.

Revision ID: 0022_paper_trading
Revises: 0021_trading_drawings
Create Date: 2026-11-30 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0022_paper_trading'
down_revision = '0021_trading_drawings'
branch_labels = None
depends_on = None


def _user():
    return sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE')


def upgrade():
    op.create_table(
        'paper_account',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('start_balance', sa.Float(), nullable=False),
        sa.Column('cash', sa.Float(), nullable=False),
        sa.Column('fee', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('reset_at', sa.DateTime(), nullable=True),
        _user(), sa.PrimaryKeyConstraint('id'), sa.UniqueConstraint('user_id'),
    )
    op.create_table(
        'paper_order',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('side', sa.String(length=4), nullable=False),
        sa.Column('order_type', sa.String(length=6), nullable=False),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('trigger_price', sa.Float(), nullable=True),
        sa.Column('stop_loss', sa.Float(), nullable=True),
        sa.Column('take_profit', sa.Float(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('reason', sa.String(length=120), nullable=True),
        sa.Column('currency', sa.String(length=10), nullable=True),
        sa.Column('fill_price', sa.Float(), nullable=True),
        sa.Column('fx_rate', sa.Float(), nullable=True),
        sa.Column('fee', sa.Float(), nullable=True),
        sa.Column('amount_eur', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('filled_at', sa.DateTime(), nullable=True),
        _user(), sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_paper_order_user_id', 'paper_order', ['user_id'])
    op.create_table(
        'paper_position',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('currency', sa.String(length=10), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('avg_price', sa.Float(), nullable=False),
        sa.Column('cost_eur', sa.Float(), nullable=False),
        sa.Column('stop_loss', sa.Float(), nullable=True),
        sa.Column('take_profit', sa.Float(), nullable=True),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('opened_at', sa.DateTime(), nullable=True),
        _user(), sa.PrimaryKeyConstraint('id'), sa.UniqueConstraint('user_id', 'symbol'),
    )
    op.create_table(
        'paper_trade',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('currency', sa.String(length=10), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('entry_price', sa.Float(), nullable=False),
        sa.Column('exit_price', sa.Float(), nullable=False),
        sa.Column('cost_eur', sa.Float(), nullable=False),
        sa.Column('proceeds_eur', sa.Float(), nullable=False),
        sa.Column('pnl_eur', sa.Float(), nullable=False),
        sa.Column('exit_reason', sa.String(length=12), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('opened_at', sa.DateTime(), nullable=True),
        sa.Column('closed_at', sa.DateTime(), nullable=True),
        _user(), sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_paper_trade_user_id', 'paper_trade', ['user_id'])


def downgrade():
    op.drop_index('ix_paper_trade_user_id', table_name='paper_trade')
    op.drop_table('paper_trade')
    op.drop_table('paper_position')
    op.drop_index('ix_paper_order_user_id', table_name='paper_order')
    op.drop_table('paper_order')
    op.drop_table('paper_account')
