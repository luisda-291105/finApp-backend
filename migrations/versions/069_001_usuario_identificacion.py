"""Add the identity document field to usuario."""

import sqlalchemy as sa
from alembic import op

revision = "069_001"
down_revision = "068_002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("identificacion", sa.String(length=50), nullable=True))
    op.execute("UPDATE usuario SET identificacion = id_usuario WHERE identificacion IS NULL")
    op.create_index(
        "uq_usuario_identificacion", "usuario", ["identificacion"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_usuario_identificacion", table_name="usuario")
    op.drop_column("usuario", "identificacion")
