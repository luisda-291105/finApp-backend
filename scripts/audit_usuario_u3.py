"""Read-only row audit for spec 069 U3. Never writes or prints password hashes."""

from __future__ import annotations

import argparse
import re
import unicodedata
from urllib.parse import urlsplit

from sqlalchemy import create_engine, text

from app.shared.config import get_settings


def _proposal(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    value = unicodedata.normalize("NFKC", value).strip()
    if field == "nombre":
        return " ".join(value.split())
    if field == "identificacion":
        return value.upper()
    if field == "correo":
        return value.lower() or None
    if field == "telefono":
        return re.sub(r"[\s().-]", "", value) or None
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-read-only", action="store_true",
                        help="Confirma que la conexión apunta a una base de auditoría local.")
    args = parser.parse_args()
    if not args.confirm_read_only:
        parser.error("pasa --confirm-read-only para habilitar la conexión de solo lectura")
    url = get_settings().database_url
    if not url:
        parser.error("DATABASE_URL no está configurada")
    parsed = urlsplit(url)
    allowed_host = parsed.hostname in {"localhost", "127.0.0.1"}
    allowed_database = parsed.path.lstrip("/") == "finApp_test"
    if not allowed_host or parsed.port != 3307 or not allowed_database:
        parser.error("auditoría permitida solo en localhost:3307/finApp_test")

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT id_usuario, identificacion, nombre, correo, telefono "
                "FROM usuario ORDER BY id_usuario"
            )).mappings()
            for row in rows:
                print({
                    "id_usuario": row["id_usuario"],
                    "identificacion": row["identificacion"],
                    "nombre": row["nombre"],
                    "correo": row["correo"],
                    "telefono": row["telefono"],
                    "propuesta": {
                        key: _proposal(row[key], key)
                        for key in ("identificacion", "nombre", "correo", "telefono")
                    },
                })
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
