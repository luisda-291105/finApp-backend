"""Require an identity document for every usuario."""

import sqlalchemy as sa
from alembic import context, op

revision = "069_003"
down_revision = "069_002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        connection = op.get_bind()
        missing: int = int(
            connection.execute(
                sa.text("SELECT COUNT(*) FROM usuario WHERE identificacion IS NULL")
            ).scalar_one()
        )
        if missing:
            raise RuntimeError(
                f"Migración 069_003 detenida: {missing} usuario(s) sin identificacion. "
                "Asigna y aprueba un documento para cada fila antes de continuar."
            )
    op.alter_column(
        "usuario",
        "identificacion",
        existing_type=sa.String(length=50),
        nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "usuario",
        "identificacion",
        existing_type=sa.String(length=50),
        nullable=True,
    )
