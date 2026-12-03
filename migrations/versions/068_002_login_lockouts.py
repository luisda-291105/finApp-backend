"""Add persistent layered login lockouts."""

import sqlalchemy as sa
from alembic import op

revision = "068_002"
down_revision = "068_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_lockouts",
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lock_level", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("scope", "key_hash", name="pk_login_lockouts"),
    )
    op.create_index("idx_login_lockouts_locked_until", "login_lockouts", ["locked_until"])


def downgrade() -> None:
    op.drop_index("idx_login_lockouts_locked_until", table_name="login_lockouts")
    op.drop_table("login_lockouts")
