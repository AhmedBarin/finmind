"""add google auth fields to users

Revision ID: a8e3f8c0ac80
Revises: a61b9f74c205
Create Date: 2026-12-03 23:26:28.139834

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a8e3f8c0ac80'
down_revision: Union[str, Sequence[str], None] = 'a61b9f74c205'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=255),
        nullable=True,
    )
    op.add_column(
        "users",
        sa.Column(
            "auth_provider",
            sa.String(length=20),
            server_default="local",
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column("google_sub", sa.String(length=255), nullable=True),
    )
    op.create_index(op.f("ix_users_google_sub"), "users", ["google_sub"], unique=True)


def downgrade() -> None:
    """Downgrade schema.

    Not supported once passwordless (Google) users exist in ``users``, because
    reverting ``hashed_password`` to ``NOT NULL`` cannot restore passwords for
    those rows. Remove or backfill any rows with ``hashed_password IS NULL``
    first if an explicit rollback is required.
    """
    bind = op.get_bind()
    has_passwordless_users = bind.execute(
        sa.text("SELECT 1 FROM users WHERE hashed_password IS NULL LIMIT 1")
    ).scalar_one_or_none()
    if has_passwordless_users is not None:
        raise RuntimeError(
            "Cannot downgrade migration a8e3f8c0ac80 while users with "
            "hashed_password IS NULL (Google-only accounts) exist."
        )

    op.drop_index(op.f("ix_users_google_sub"), table_name="users")
    op.drop_column("users", "google_sub")
    op.drop_column("users", "auth_provider")
    op.alter_column(
        "users",
        "hashed_password",
        existing_type=sa.String(length=255),
        nullable=False,
    )
