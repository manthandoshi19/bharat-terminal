"""add auth sessions and refresh tokens

Adds server-managed authentication session and hashed refresh-token storage,
including cascading foreign keys and a partial unique index that permits at
most one active refresh token per session.

Revision ID: 8c4f2a91d7e3
Revises: 5065da1bdbf8
Create Date: 2026-12-25 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.types import UTCDateTime

# revision identifiers, used by Alembic.
revision: str = '8c4f2a91d7e3'
down_revision: Union[str, Sequence[str], None] = '5065da1bdbf8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ACTIVE_REFRESH_TOKEN_PREDICATE = sa.text(
    "consumed_at IS NULL AND revoked_at IS NULL"
)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'auth_sessions',
        sa.Column('id', sa.Uuid(as_uuid=True), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('last_refreshed_at', UTCDateTime(), nullable=False),
        sa.Column('expires_at', UTCDateTime(), nullable=False),
        sa.Column('idle_expires_at', UTCDateTime(), nullable=False),
        sa.Column('revoked_at', UTCDateTime(), nullable=True),
        sa.Column('revocation_reason', sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.id'],
            name=op.f('fk_auth_sessions_user_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_auth_sessions')),
    )
    op.create_index(
        op.f('ix_auth_sessions_expires_at'),
        'auth_sessions',
        ['expires_at'],
        unique=False,
    )
    op.create_index(
        op.f('ix_auth_sessions_idle_expires_at'),
        'auth_sessions',
        ['idle_expires_at'],
        unique=False,
    )
    op.create_index(
        op.f('ix_auth_sessions_user_id'),
        'auth_sessions',
        ['user_id'],
        unique=False,
    )

    op.create_table(
        'auth_refresh_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.Uuid(as_uuid=True), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('expires_at', UTCDateTime(), nullable=False),
        sa.Column('consumed_at', UTCDateTime(), nullable=True),
        sa.Column('revoked_at', UTCDateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ['session_id'],
            ['auth_sessions.id'],
            name=op.f('fk_auth_refresh_tokens_session_id_auth_sessions'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_auth_refresh_tokens')),
        sa.UniqueConstraint(
            'token_hash', name=op.f('uq_auth_refresh_tokens_token_hash')
        ),
    )
    op.create_index(
        op.f('ix_auth_refresh_tokens_expires_at'),
        'auth_refresh_tokens',
        ['expires_at'],
        unique=False,
    )
    op.create_index(
        op.f('ix_auth_refresh_tokens_session_id'),
        'auth_refresh_tokens',
        ['session_id'],
        unique=False,
    )
    op.create_index(
        'uq_auth_refresh_tokens_active_session',
        'auth_refresh_tokens',
        ['session_id'],
        unique=True,
        sqlite_where=_ACTIVE_REFRESH_TOKEN_PREDICATE,
        postgresql_where=_ACTIVE_REFRESH_TOKEN_PREDICATE,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        'uq_auth_refresh_tokens_active_session',
        table_name='auth_refresh_tokens',
    )
    op.drop_index(
        op.f('ix_auth_refresh_tokens_session_id'),
        table_name='auth_refresh_tokens',
    )
    op.drop_index(
        op.f('ix_auth_refresh_tokens_expires_at'),
        table_name='auth_refresh_tokens',
    )
    op.drop_table('auth_refresh_tokens')

    op.drop_index(
        op.f('ix_auth_sessions_user_id'),
        table_name='auth_sessions',
    )
    op.drop_index(
        op.f('ix_auth_sessions_idle_expires_at'),
        table_name='auth_sessions',
    )
    op.drop_index(
        op.f('ix_auth_sessions_expires_at'),
        table_name='auth_sessions',
    )
    op.drop_table('auth_sessions')
