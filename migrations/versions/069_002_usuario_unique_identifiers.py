"""Enforce unique human identifiers after a read-only conflict preflight."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision = "069_002"
down_revision = "069_001"
branch_labels = None
depends_on = None

_INDEXES = {
    "nombre": "uq_usuario_nombre",
    "correo": "uq_usuario_u3_correo",
    "telefono": "uq_usuario_u3_telefono",
}


def _unique_columns(connection: sa.Connection) -> set[tuple[str, ...]]:
    inspector = sa.inspect(connection)
    def columns(values: Sequence[str | None] | None) -> tuple[str, ...]:
        return tuple(column for column in (values or ()) if column is not None)

    result = {columns(index.get("column_names")) for index in inspector.get_indexes("usuario")
              if index.get("unique")}
    result.update(
        columns(index.get("column_names"))
        for index in inspector.get_unique_constraints("usuario")
    )
    return result


def _preflight(connection: sa.Connection) -> list[str]:
    conflicts: list[str] = []
    unique_columns = _unique_columns(connection)
    duplicate_queries = {
        "nombre": sa.text(
            "SELECT COUNT(*) FROM (SELECT 1 FROM usuario WHERE nombre IS NOT NULL "
            "GROUP BY nombre HAVING COUNT(*) > 1) AS duplicated"
        ),
        "correo": sa.text(
            "SELECT COUNT(*) FROM (SELECT 1 FROM usuario WHERE correo IS NOT NULL "
            "GROUP BY correo HAVING COUNT(*) > 1) AS duplicated"
        ),
        "telefono": sa.text(
            "SELECT COUNT(*) FROM (SELECT 1 FROM usuario WHERE telefono IS NOT NULL "
            "GROUP BY telefono HAVING COUNT(*) > 1) AS duplicated"
        ),
    }
    for field in ("nombre", "correo", "telefono"):
        if field == "nombre" or (field,) not in unique_columns:
            count: int = int(connection.execute(duplicate_queries[field]).scalar_one())
            if count:
                conflicts.append(f"duplicados en {field}: {count} grupo(s)")
    cross_count: int = int(
        connection.execute(sa.text(
            "SELECT COUNT(*) FROM usuario a JOIN usuario b "
            "ON a.nombre = b.identificacion AND a.id_usuario <> b.id_usuario"
        )).scalar_one()
    )
    if cross_count:
        conflicts.append(
            f"conflictos cruzados nombre/identificacion: {cross_count} coincidencia(s)"
        )
    return conflicts


def upgrade() -> None:
    if context.is_offline_mode():
        op.create_index(_INDEXES["nombre"], "usuario", ["nombre"], unique=True)
        return
    connection = op.get_bind()
    conflicts = _preflight(connection)
    if conflicts:
        raise RuntimeError(
            "Migración 069_002 detenida: " + "; ".join(conflicts) +
            ". Ejecuta scripts/audit_usuario_u3.py, resuelve y aprueba cada fila, "
            "y vuelve a ejecutar; no se modificaron datos."
        )
    unique_columns = _unique_columns(connection)
    for field, index_name in _INDEXES.items():
        if field == "nombre" or (field,) not in unique_columns:
            op.create_index(index_name, "usuario", [field], unique=True)


def downgrade() -> None:
    if context.is_offline_mode():
        op.drop_index(_INDEXES["nombre"], table_name="usuario")
        return
    inspector = sa.inspect(op.get_bind())
    names = {item["name"] for item in inspector.get_indexes("usuario")}
    for name in reversed(tuple(_INDEXES.values())):
        if name in names:
            op.drop_index(name, table_name="usuario")
