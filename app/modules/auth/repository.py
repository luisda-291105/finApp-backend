"""Authentication-owned access to users in the existing usuario table."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.shared.config import get_settings


@dataclass
class AuthUser:
    id_usuario: str
    nombre: str
    correo: str | None
    telefono: str | None
    password_hash: str
    fecha_creacion: date
    activo: bool = True
    credential_version: int = 0


class UserRepository(Protocol):
    def find_candidates(self, identifier: str) -> list[AuthUser]: ...

    def update_password(self, user_id: str, password_hash: str) -> None: ...


class SqlAlchemyUserRepository:
    """Parameterized SQL adapter for auth's owned user lookup and credential update."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def find_candidates(self, identifier: str) -> list[AuthUser]:
        normalized = identifier.strip()
        normalized_lower = normalized.casefold()
        phone = re.sub(r"[\s().-]", "", normalized)
        query = text(
            """
            SELECT id_usuario, nombre, correo, telefono, contrasena,
                   fecha_creacion, COALESCE(activo, 1) AS activo,
                   COALESCE(credential_version, 0) AS credential_version
            FROM usuario
            WHERE id_usuario = :identifier
               OR LOWER(correo) = :identifier_lower
               OR LOWER(nombre) = :identifier_lower
               OR telefono = :phone
            """
        )
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    query,
                    {
                        "identifier": normalized,
                        "identifier_lower": normalized_lower,
                        "phone": phone,
                    },
                )
                .mappings()
                .all()
            )
        return [self._map_user(row) for row in rows]

    def update_password(self, user_id: str, password_hash: str) -> None:
        query = text("UPDATE usuario SET contrasena = :password_hash WHERE id_usuario = :user_id")
        with self._engine.begin() as connection:
            result = connection.execute(query, {"password_hash": password_hash, "user_id": user_id})
            if result.rowcount != 1:
                raise LookupError("No se encontró el usuario para guardar la nueva contraseña.")

    @staticmethod
    def _map_user(row: object) -> AuthUser:
        values = row  # SQLAlchemy RowMapping; narrowed through mapping access below.
        created = values["fecha_creacion"]  # type: ignore[index]
        if isinstance(created, datetime):
            created = created.date()
        if isinstance(created, str):
            created = date.fromisoformat(created)
        if not isinstance(created, date):
            raise ValueError("La fecha de creación del usuario no es válida.")
        return AuthUser(
            id_usuario=str(values["id_usuario"]),  # type: ignore[index]
            nombre=str(values["nombre"]),  # type: ignore[index]
            correo=values["correo"],  # type: ignore[index]
            telefono=values["telefono"],  # type: ignore[index]
            password_hash=str(values["contrasena"]),  # type: ignore[index]
            fecha_creacion=created,
            activo=bool(values["activo"]),  # type: ignore[index]
            credential_version=int(values["credential_version"]),  # type: ignore[index]
        )


@lru_cache(maxsize=4)
def _repository_for_url(database_url: str) -> SqlAlchemyUserRepository:
    return SqlAlchemyUserRepository(create_engine(database_url, pool_pre_ping=True))


def get_user_repository() -> UserRepository:
    database_url = get_settings().database_url
    if not database_url:
        raise RuntimeError("DATABASE_URL no está configurada para el repositorio de auth.")
    return _repository_for_url(database_url)
