"""income from day

Haushaltsbuch: user.income_from_day - Einnahmen ab diesem Tag zählen zum nächsten Monat.
Nur eine neue Spalte, Buchungen und ihre Daten bleiben unverändert.

Revision ID: 0024_income_from_day
Revises: 0023_screener
Create Date: 2026-12-21 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0024_income_from_day'
down_revision = '0023_screener'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('user', sa.Column('income_from_day', sa.Integer(), nullable=True, server_default='25'))


def downgrade():
    with op.batch_alter_table('user') as batch_op:
        batch_op.drop_column('income_from_day')
