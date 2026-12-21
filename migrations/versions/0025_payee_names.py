"""payee names

Lesbare Namen für importierte Buchungen: payee_name (vom Nutzer vergebener Name je Empfänger) und
transaction.custom_name (Name nur für eine einzelne Buchung). Die Originaltexte bleiben unverändert.

Revision ID: 0025_payee_names
Revises: 0024_income_from_day
Create Date: 2026-12-21 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0025_payee_names'
down_revision = '0024_income_from_day'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'payee_name',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=200), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'key'),
    )
    op.add_column('transaction', sa.Column('custom_name', sa.String(length=200), nullable=True))


def downgrade():
    with op.batch_alter_table('transaction') as batch_op:
        batch_op.drop_column('custom_name')
    op.drop_table('payee_name')
