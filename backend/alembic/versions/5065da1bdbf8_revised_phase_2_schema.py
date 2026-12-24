"""revised phase 2 schema

Adds market indices/index history, 52-week company fields, exchange-scoped
company symbol uniqueness, stricter OHLC/price checks, explicit simulated flags
for price/index history, new price-alert fields, and named constraints.

Revision ID: 5065da1bdbf8
Revises: f0068ec6defb
Create Date: 2026-12-23 21:33:20.388265

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.types import UTCDateTime

# revision identifiers, used by Alembic.
revision: str = '5065da1bdbf8'
down_revision: Union[str, Sequence[str], None] = 'f0068ec6defb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_FK_NAMING_CONVENTION = {
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s'
}
_UQ_NAMING_CONVENTION = {'uq': 'uq_%(table_name)s_%(column_0_name)s'}
_CK_NAMING_CONVENTION = {'ck': 'ck_%(table_name)s_%(constraint_name)s'}


def _existing_check_names(inspector, table_name: str) -> list[str]:
    """Return named CHECK constraints so they can be replaced deterministically."""
    return [
        constraint['name']
        for constraint in inspector.get_check_constraints(table_name)
        if constraint.get('name')
    ]


def upgrade() -> None:
    """Upgrade schema."""
    inspector = sa.inspect(op.get_bind())
    company_checks = _existing_check_names(inspector, 'companies')
    price_history_checks = _existing_check_names(inspector, 'price_history')
    price_alert_checks = _existing_check_names(inspector, 'price_alerts')

    op.create_table(
        'market_indices',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=24), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column(
            'exchange',
            sa.Enum(
                'NSE',
                'BSE',
                name='exchange',
                native_enum=False,
                create_constraint=False,
            ),
            nullable=False,
        ),
        sa.Column('last_value', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('change_pct', sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column(
            'is_simulated',
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "exchange IN ('NSE', 'BSE')",
            name=op.f('ck_market_indices_exchange'),
        ),
        sa.CheckConstraint(
            'last_value > 0',
            name=op.f('ck_market_indices_last_value_positive'),
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_market_indices')),
        sa.UniqueConstraint('name', name=op.f('uq_market_indices_name')),
        sa.UniqueConstraint('symbol', name=op.f('uq_market_indices_symbol')),
    )
    op.create_index(
        op.f('ix_market_indices_exchange'),
        'market_indices',
        ['exchange'],
        unique=False,
    )

    op.create_table(
        'index_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('index_id', sa.Integer(), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('open', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('high', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('low', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('close', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            'is_simulated',
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.CheckConstraint('open > 0', name=op.f('ck_index_history_open_positive')),
        sa.CheckConstraint('high > 0', name=op.f('ck_index_history_high_positive')),
        sa.CheckConstraint('low > 0', name=op.f('ck_index_history_low_positive')),
        sa.CheckConstraint('close > 0', name=op.f('ck_index_history_close_positive')),
        sa.CheckConstraint('high >= low', name=op.f('ck_index_history_high_low')),
        sa.CheckConstraint('high >= open', name=op.f('ck_index_history_high_open')),
        sa.CheckConstraint('high >= close', name=op.f('ck_index_history_high_close')),
        sa.CheckConstraint('low <= open', name=op.f('ck_index_history_low_open')),
        sa.CheckConstraint('low <= close', name=op.f('ck_index_history_low_close')),
        sa.ForeignKeyConstraint(
            ['index_id'],
            ['market_indices.id'],
            name=op.f('fk_index_history_index_id_market_indices'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_index_history')),
        sa.UniqueConstraint(
            'index_id', 'trade_date', name='uq_index_history_index_date'
        ),
    )
    op.create_index(
        op.f('ix_index_history_index_id'),
        'index_history',
        ['index_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_index_history_trade_date'),
        'index_history',
        ['trade_date'],
        unique=False,
    )

    with op.batch_alter_table(
        'companies',
        schema=None,
        naming_convention=_UQ_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.add_column(
            sa.Column('week_52_high', sa.Numeric(precision=12, scale=2), nullable=True)
        )
        batch_op.add_column(
            sa.Column('week_52_low', sa.Numeric(precision=12, scale=2), nullable=True)
        )
        # Replace legacy check names with the model naming convention.
        for constraint_name in company_checks:
            batch_op.drop_constraint(op.f(constraint_name), type_='check')
        # Legacy schema enforced symbol-only uniqueness; replace it with
        # exchange-scoped (symbol, exchange) uniqueness.
        batch_op.drop_constraint(op.f('uq_companies_symbol'), type_='unique')
        batch_op.create_unique_constraint(
            'uq_companies_symbol_exchange', ['symbol', 'exchange']
        )
        batch_op.create_check_constraint(
            op.f('ck_companies_exchange'), "exchange IN ('NSE', 'BSE')"
        )
        batch_op.create_check_constraint(
            op.f('ck_companies_last_price_positive'), 'last_price > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_companies_week_52_high_positive'),
            'week_52_high IS NULL OR week_52_high > 0',
        )
        batch_op.create_check_constraint(
            op.f('ck_companies_week_52_low_positive'),
            'week_52_low IS NULL OR week_52_low > 0',
        )
        batch_op.create_check_constraint(
            op.f('ck_companies_week_52_high_low'),
            'week_52_high IS NULL OR week_52_low IS NULL OR week_52_high >= week_52_low',
        )

    # Backfill the new 52-week range columns for existing companies from their
    # stored price history (static SQL, no interpolated values).
    op.execute(
        sa.text(
            'UPDATE companies '
            'SET week_52_high = ('
            'SELECT MAX(high) FROM price_history '
            'WHERE price_history.company_id = companies.id'
            '), '
            'week_52_low = ('
            'SELECT MIN(low) FROM price_history '
            'WHERE price_history.company_id = companies.id'
            ') '
            'WHERE week_52_high IS NULL AND week_52_low IS NULL AND EXISTS ('
            'SELECT 1 FROM price_history '
            'WHERE price_history.company_id = companies.id'
            ')'
        )
    )

    with op.batch_alter_table(
        'price_alerts',
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.add_column(
            sa.Column(
                'is_active',
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column('triggered_at', UTCDateTime(), nullable=True)
        )
        for constraint_name in price_alert_checks:
            batch_op.drop_constraint(op.f(constraint_name), type_='check')
        batch_op.create_check_constraint(
            op.f('ck_price_alerts_target_price_positive'), 'target_price > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_alerts_alert_condition'),
            "condition IN ('ABOVE', 'BELOW')",
        )
    op.create_index(
        op.f('ix_price_alerts_is_active'),
        'price_alerts',
        ['is_active'],
        unique=False,
    )

    with op.batch_alter_table(
        'price_history',
        schema=None,
        naming_convention=_FK_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.add_column(
            sa.Column(
                'is_simulated',
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        for constraint_name in price_history_checks:
            batch_op.drop_constraint(op.f(constraint_name), type_='check')
        batch_op.create_check_constraint(
            op.f('ck_price_history_open_positive'), 'open > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_high_positive'), 'high > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_low_positive'), 'low > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_close_positive'), 'close > 0'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_high_low'), 'high >= low'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_high_open'), 'high >= open'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_high_close'), 'high >= close'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_low_open'), 'low <= open'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_low_close'), 'low <= close'
        )
        batch_op.create_check_constraint(
            op.f('ck_price_history_volume_non_negative'), 'volume >= 0'
        )

    # Normalise the legacy unnamed users.email unique constraint to the
    # naming-convention name so autogenerate sees no drift.
    with op.batch_alter_table(
        'users',
        schema=None,
        naming_convention=_UQ_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.drop_constraint(op.f('uq_users_email'), type_='unique')
        batch_op.create_unique_constraint('uq_users_email', ['email'])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table(
        'price_history',
        schema=None,
        naming_convention=_CK_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.drop_constraint(
            op.f('ck_price_history_open_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_high_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_low_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_close_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_high_open'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_high_close'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_low_open'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_price_history_low_close'), type_='check'
        )
        batch_op.drop_column('is_simulated')

    op.drop_index(op.f('ix_price_alerts_is_active'), table_name='price_alerts')
    with op.batch_alter_table(
        'price_alerts', schema=None, recreate='always'
    ) as batch_op:
        batch_op.drop_column('triggered_at')
        batch_op.drop_column('is_active')

    with op.batch_alter_table(
        'companies',
        schema=None,
        naming_convention=_UQ_NAMING_CONVENTION,
        recreate='always',
    ) as batch_op:
        batch_op.drop_constraint(
            op.f('ck_companies_week_52_high_low'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_companies_week_52_low_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_companies_week_52_high_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('ck_companies_last_price_positive'), type_='check'
        )
        batch_op.drop_constraint(
            op.f('uq_companies_symbol_exchange'), type_='unique'
        )
        batch_op.drop_column('week_52_low')
        batch_op.drop_column('week_52_high')
        batch_op.create_unique_constraint('uq_companies_symbol', ['symbol'])

    op.drop_index(op.f('ix_index_history_trade_date'), table_name='index_history')
    op.drop_index(op.f('ix_index_history_index_id'), table_name='index_history')
    op.drop_table('index_history')
    op.drop_index(op.f('ix_market_indices_exchange'), table_name='market_indices')
    op.drop_table('market_indices')
