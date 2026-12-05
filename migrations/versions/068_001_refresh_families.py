"""Persist refresh token families compatible with Spring migration 075."""

import sqlalchemy as sa
from alembic import op

revision = "068_001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_familia",
        sa.Column("family_id", sa.String(36), primary_key=True, nullable=False),
        sa.Column("id_usuario", sa.String(36), nullable=False),
        sa.Column("hash_actual", sa.String(64), nullable=False),
        sa.Column("hash_anterior", sa.String(64)),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("credential_version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["id_usuario"], ["usuario.id_usuario"], name="fk_refresh_familia_usuario"
        ),
    )
    op.create_index("idx_refresh_familia_usuario", "refresh_familia", ["id_usuario"])
    op.create_index("idx_refresh_familia_vencimiento", "refresh_familia", ["absolute_expires_at"])


def downgrade() -> None:
    op.drop_constraint(
        "fk_refresh_familia_usuario", "refresh_familia", type_="foreignkey"
    )
    op.drop_index("idx_refresh_familia_vencimiento", table_name="refresh_familia")
    op.drop_index("idx_refresh_familia_usuario", table_name="refresh_familia")
    op.drop_table("refresh_familia")
