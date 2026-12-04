"""Persistence adapter for usuario-owned records."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.modules.usuarios.errors import IdentificadorDuplicado
from app.modules.usuarios.schemas import Usuario
from app.shared.config import get_settings


class UsuarioRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def buscar_por_identificador(self, valor: str) -> list[Usuario]:
        normalized = valor.strip()
        normalized_lower = normalized.casefold()
        phone = re.sub(r"[\s().-]", "", normalized)
        query = text(
            """
            SELECT id_usuario, identificacion, nombre, correo, telefono, contrasena,
                   fecha_creacion, COALESCE(activo, 1) AS activo,
                   COALESCE(credential_version, 0) AS credential_version
            FROM usuario
            WHERE id_usuario = :value
               OR identificacion = :value
               OR LOWER(correo) = :value_lower
               OR LOWER(nombre) = :value_lower
               OR telefono = :phone
            """
        )
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    query,
                    {"value": normalized, "value_lower": normalized_lower, "phone": phone},
                )
                .mappings()
                .all()
            )
        return [self._map_usuario(row) for row in rows]

    def buscar_por_id(self, user_id: str) -> Usuario | None:
        query = text(
            """SELECT id_usuario, identificacion, nombre, correo, telefono, contrasena,
                      fecha_creacion, COALESCE(activo, 1) AS activo,
                      COALESCE(credential_version, 0) AS credential_version
               FROM usuario WHERE id_usuario = :user_id"""
        )
        with self._engine.connect() as connection:
            row = connection.execute(query, {"user_id": user_id}).mappings().first()
        return self._map_usuario(row) if row else None

    def buscar_por_nombre(self, nombre: str) -> list[Usuario]:
        query = text(
            """SELECT id_usuario, identificacion, nombre, correo, telefono, contrasena,
                      fecha_creacion, COALESCE(activo, 1) AS activo,
                      COALESCE(credential_version, 0) AS credential_version
               FROM usuario WHERE LOWER(nombre) = LOWER(:name)"""
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query, {"name": nombre}).mappings().all()
        return [self._map_usuario(row) for row in rows]

    def actualizar_hash(
        self, user_id: str, password_hash: str, previous_hash: str | None = None
    ) -> bool:
        if previous_hash is None:
            query = text("UPDATE usuario SET contrasena=:new_hash WHERE id_usuario=:user_id")
            params = {"new_hash": password_hash, "user_id": user_id}
        else:
            query = text(
                """UPDATE usuario SET contrasena=:new_hash
                   WHERE id_usuario=:user_id AND contrasena=:old_hash"""
            )
            params = {"new_hash": password_hash, "user_id": user_id, "old_hash": previous_hash}
        with self._engine.begin() as connection:
            result = connection.execute(query, params)
        return result.rowcount == 1

    def crear(
        self,
        identificacion: str | None,
        name: str,
        email: str | None,
        phone: str | None,
        password_hash: str,
    ) -> Usuario:
        actual_id = str(uuid.uuid4())
        today = date.today()
        try:
            with self._engine.connect() as connection:
                locked = self._acquire_identifier_lock(connection)
                try:
                    with connection.begin():
                        self._check_cross_identifier(connection, identificacion, name)
                        connection.execute(
                            text("""INSERT INTO usuario
                                (id_usuario, identificacion, nombre, correo, telefono, contrasena,
                                 fecha_creacion, activo, credential_version)
                                VALUES (:id, :identificacion, :name, :email, :phone, :password_hash,
                                        :created, 1, 0)"""),
                            {
                                "id": actual_id,
                                "identificacion": identificacion,
                                "name": name,
                                "email": email,
                                "phone": phone,
                                "password_hash": password_hash,
                                "created": today,
                            },
                        )
                finally:
                    if locked:
                        self._release_identifier_lock(connection)
        except IntegrityError as error:
            field = self._duplicate_field(identificacion, name, email, phone)
            raise IdentificadorDuplicado(field or "identificacion") from error
        return Usuario(
            actual_id, identificacion, name, email, phone, password_hash, today
        )

    def hay_usuarios_registrados(self) -> bool:
        with self._engine.connect() as connection:
            result = connection.execute(text("SELECT EXISTS(SELECT 1 FROM usuario)"))
            return bool(result.scalar_one())

    def contar_hashes_legacy(self) -> int:
        with self._engine.connect() as connection:
            return int(
                connection.execute(
                    text("""SELECT COUNT(*) FROM usuario WHERE contrasena IS NOT NULL
                           AND contrasena NOT LIKE '$argon2%'""")
                ).scalar_one()
            )

    def _duplicate_field(
        self,
        identification: str | None,
        name: str,
        email: str | None,
        phone: str | None,
    ) -> str | None:
        checks = (
            ("identificacion", "SELECT 1 FROM usuario WHERE identificacion=:value", identification),
            ("nombre", "SELECT 1 FROM usuario WHERE nombre=:value", name),
            ("correo", "SELECT 1 FROM usuario WHERE LOWER(correo)=:value", email),
            ("telefono", "SELECT 1 FROM usuario WHERE telefono=:value", phone),
        )
        with self._engine.connect() as connection:
            for field, query, value in checks:
                if value and connection.execute(text(query), {"value": value}).first():
                    return field
        return None

    def _check_cross_identifier(
        self, connection: Any, identification: str | None, name: str
    ) -> None:
        if identification and connection.execute(
            text("SELECT 1 FROM usuario WHERE nombre=:value LIMIT 1"),
            {"value": identification},
        ).first():
            raise IdentificadorDuplicado("identificacion")
        if connection.execute(
            text("SELECT 1 FROM usuario WHERE identificacion=:value LIMIT 1"),
            {"value": name},
        ).first():
            raise IdentificadorDuplicado("nombre")

    def _acquire_identifier_lock(self, connection: Any) -> bool:
        if self._engine.dialect.name != "mysql":
            return False
        result = connection.execute(
            text("SELECT GET_LOCK(:lock_name, :timeout)"),
            {"lock_name": "finapp:usuario:cross_identifiers", "timeout": 5},
        )
        acquired = result.scalar_one() == 1
        connection.commit()
        if not acquired:
            raise TimeoutError("No fue posible adquirir el candado de identificadores de usuario.")
        return True

    @staticmethod
    def _release_identifier_lock(connection: Any) -> None:
        connection.execute(
            text("SELECT RELEASE_LOCK(:lock_name)"),
            {"lock_name": "finapp:usuario:cross_identifiers"},
        )
        connection.commit()

    @staticmethod
    def _map_usuario(row: Any) -> Usuario:
        created = row["fecha_creacion"]
        if isinstance(created, datetime):
            created = created.date()
        if isinstance(created, str):
            created = date.fromisoformat(created)
        if not isinstance(created, date):
            raise ValueError("La fecha de creación del usuario no es válida.")
        return Usuario(
            id_usuario=str(row["id_usuario"]),
            identificacion=row["identificacion"],
            nombre=str(row["nombre"]),
            correo=row["correo"],
            telefono=row["telefono"],
            password_hash=str(row["contrasena"]),
            fecha_creacion=created,
            activo=bool(row["activo"]),
            credential_version=int(row["credential_version"]),
        )


@lru_cache(maxsize=4)
def _repository_for_url(database_url: str) -> UsuarioRepository:
    return UsuarioRepository(create_engine(database_url, pool_pre_ping=True))


def get_usuario_repository() -> UsuarioRepository:
    database_url = get_settings().database_url
    if not database_url:
        raise RuntimeError("DATABASE_URL no está configurada para usuarios.")
    return _repository_for_url(database_url)
