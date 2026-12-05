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
        """usuarios.buscar_por_id: recupera el perfil interno por UUID."""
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
        """usuarios.buscar_por_nombre: consulta nombres sin distinguir mayúsculas."""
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
        """usuarios.actualizar_hash: guarda un hash con control optimista opcional."""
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
        """usuarios.crear: inserta el perfil bajo el candado de identificadores."""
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
        """usuarios.hay_usuarios_registrados: comprueba si existe alguna cuenta."""
        with self._engine.connect() as connection:
            result = connection.execute(text("SELECT EXISTS(SELECT 1 FROM usuario)"))
            return bool(result.scalar_one())

    def contar_hashes_legacy(self) -> int:
        """usuarios.contar_hashes_legacy: cuenta formatos heredados sin leer hashes."""
        formats = self.contar_hashes_por_formato()
        return sum(count for name, count in formats.items() if name != "argon2id")

    def contar_hashes_por_formato(self) -> dict[str, int]:
        """usuarios.contar_hashes_por_formato: cuenta prefijos sin exponer hashes."""
        with self._engine.connect() as connection:
            row = connection.execute(
                text(
                    """SELECT
                    COALESCE(SUM(CASE WHEN contrasena LIKE '$argon2id$%'
                        THEN 1 ELSE 0 END), 0) AS argon2id,
                    COALESCE(SUM(CASE WHEN contrasena LIKE '$argon2%'
                        AND contrasena NOT LIKE '$argon2id$%'
                        THEN 1 ELSE 0 END), 0) AS argon2_other,
                    COALESCE(SUM(CASE WHEN contrasena LIKE 'pbkdf2$%'
                        THEN 1 ELSE 0 END), 0) AS pbkdf2,
                    COALESCE(SUM(CASE WHEN contrasena LIKE '$2%'
                        THEN 1 ELSE 0 END), 0) AS bcrypt,
                    COALESCE(SUM(CASE WHEN contrasena IS NOT NULL
                        AND contrasena NOT LIKE '$argon2%'
                        AND contrasena NOT LIKE 'pbkdf2$%'
                        AND contrasena NOT LIKE '$2%'
                        THEN 1 ELSE 0 END), 0) AS legacy
                    FROM usuario"""
                )
            ).mappings().one()
            return {
                name: int(row[name])
                for name in ("argon2id", "argon2_other", "pbkdf2", "bcrypt", "legacy")
            }

    def _duplicate_field(
        self,
        identification: str | None,
        name: str,
        email: str | None,
        phone: str | None,
        excluded_user_id: str | None = None,
    ) -> str | None:
        """usuarios._duplicate_field: identifica qué índice único causó el conflicto."""
        checks = (
            (
                "identificacion",
                "SELECT 1 FROM usuario WHERE identificacion=:value "
                "AND (:excluded IS NULL OR id_usuario<>:excluded)",
                identification,
            ),
            (
                "nombre",
                "SELECT 1 FROM usuario WHERE nombre=:value "
                "AND (:excluded IS NULL OR id_usuario<>:excluded)",
                name,
            ),
            (
                "correo",
                "SELECT 1 FROM usuario WHERE LOWER(correo)=:value "
                "AND (:excluded IS NULL OR id_usuario<>:excluded)",
                email,
            ),
            (
                "telefono",
                "SELECT 1 FROM usuario WHERE telefono=:value "
                "AND (:excluded IS NULL OR id_usuario<>:excluded)",
                phone,
            ),
        )
        with self._engine.connect() as connection:
            for field, query, value in checks:
                params = {"value": value, "excluded": excluded_user_id}
                if value and connection.execute(text(query), params).first():
                    return field
        return None

    def _check_cross_identifier(
        self,
        connection: Any,
        identification: str | None,
        name: str,
        excluded_user_id: str | None = None,
    ) -> None:
        """usuarios._check_cross_identifier: evita cruces entre nombre e identificación."""
        if identification and connection.execute(
            text("""SELECT 1 FROM usuario WHERE nombre=:value
                   AND (:excluded IS NULL OR id_usuario<>:excluded) LIMIT 1"""),
            {"value": identification, "excluded": excluded_user_id},
        ).first():
            raise IdentificadorDuplicado("identificacion")
        if connection.execute(
            text("""SELECT 1 FROM usuario WHERE identificacion=:value
                   AND (:excluded IS NULL OR id_usuario<>:excluded) LIMIT 1"""),
            {"value": name, "excluded": excluded_user_id},
        ).first():
            raise IdentificadorDuplicado("nombre")

    def actualizar(
        self,
        user_id: str,
        identification: str,
        name: str,
        email: str | None,
        phone: str | None,
        password_hash: str | None,
    ) -> Usuario | None:
        """usuarios.actualizar: cambia el perfil sin alterar su UUID interno."""
        try:
            with self._engine.connect() as connection:
                locked = self._acquire_identifier_lock(connection)
                try:
                    with connection.begin():
                        query = "SELECT id_usuario FROM usuario WHERE id_usuario=:user_id"
                        if self._engine.dialect.name == "mysql":
                            query += " FOR UPDATE"
                        exists = connection.execute(
                            text(query), {"user_id": user_id}
                        ).first()
                        if not exists:
                            return None
                        self._check_cross_identifier(
                            connection, identification, name, user_id
                        )
                        connection.execute(
                            text("""UPDATE usuario SET identificacion=:identification,
                                   nombre=:name, correo=:email, telefono=:phone,
                                   contrasena=COALESCE(:password_hash, contrasena)
                                   WHERE id_usuario=:user_id"""),
                            {
                                "identification": identification,
                                "name": name,
                                "email": email,
                                "phone": phone,
                                "password_hash": password_hash,
                                "user_id": user_id,
                            },
                        )
                        row = connection.execute(
                            text("""SELECT id_usuario, identificacion, nombre, correo,
                                   telefono, contrasena, fecha_creacion,
                                   COALESCE(activo, 1) AS activo,
                                   COALESCE(credential_version, 0) AS credential_version
                                   FROM usuario WHERE id_usuario=:user_id"""),
                            {"user_id": user_id},
                        ).mappings().one()
                        updated = self._map_usuario(row)
                finally:
                    if locked:
                        self._release_identifier_lock(connection)
        except IntegrityError as error:
            field = self._duplicate_field(
                identification, name, email, phone, excluded_user_id=user_id
            )
            raise IdentificadorDuplicado(field or "identificacion") from error
        return updated

    def eliminar(self, user_id: str) -> bool:
        """usuarios.eliminar: borra credenciales, sesiones y perfil en una transacción."""
        with self._engine.begin() as connection:
            query = "SELECT id_usuario FROM usuario WHERE id_usuario=:user_id"
            if self._engine.dialect.name == "mysql":
                query += " FOR UPDATE"
            if not connection.execute(text(query), {"user_id": user_id}).first():
                return False
            connection.execute(
                text("DELETE FROM credencial WHERE id_usuario=:user_id"),
                {"user_id": user_id},
            )
            connection.execute(
                text("DELETE FROM refresh_familia WHERE id_usuario=:user_id"),
                {"user_id": user_id},
            )
            result = connection.execute(
                text("DELETE FROM usuario WHERE id_usuario=:user_id"),
                {"user_id": user_id},
            )
        return result.rowcount == 1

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
