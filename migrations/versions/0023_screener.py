"""screener

Screener im Trading-Bereich: screener_row mit den Kennzahlen des nächtlichen Scans (DAX, MDAX,
S&P 500, Nasdaq 100, Top-Krypto). Nur eine neue Tabelle mit abgeleiteten Daten.

Revision ID: 0023_screener
Revises: 0022_paper_trading
Create Date: 2026-11-30 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0023_screener'
down_revision = '0022_paper_trading'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'screener_row',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('universe', sa.String(length=10), nullable=False),
        sa.Column('symbol', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('currency', sa.String(length=10), nullable=True),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('change_1d', sa.Float(), nullable=True),
        sa.Column('change_1m', sa.Float(), nullable=True),
        sa.Column('change_1y', sa.Float(), nullable=True),
        sa.Column('gap_pct', sa.Float(), nullable=True),
        sa.Column('high_52w', sa.Float(), nullable=True),
        sa.Column('low_52w', sa.Float(), nullable=True),
        sa.Column('from_high_pct', sa.Float(), nullable=True),
        sa.Column('from_low_pct', sa.Float(), nullable=True),
        sa.Column('rsi14', sa.Float(), nullable=True),
        sa.Column('sma50', sa.Float(), nullable=True),
        sa.Column('sma200', sa.Float(), nullable=True),
        sa.Column('sma200_rising', sa.Boolean(), nullable=True),
        sa.Column('cross', sa.String(length=6), nullable=True),
        sa.Column('rel_volume', sa.Float(), nullable=True),
        sa.Column('earnings_date', sa.Date(), nullable=True),
        sa.Column('as_of', sa.Date(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('universe', 'symbol'),
    )


def downgrade():
    op.drop_table('screener_row')
