"""Persistence and schema contracts for the usuario-owned module."""

from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

from app.modules.usuarios.errors import IdentificadorDuplicado
from app.modules.usuarios.models import Base, UsuarioModel
from app.modules.usuarios.repository import UsuarioRepository
from app.modules.usuarios.schemas import RegistroUsuario


def test_sqlalchemy_mapping_contains_only_usuario_and_server_defaults_uuid() -> None:
    assert set(Base.metadata.tables) == {"usuario"}
    assert UsuarioModel.__table__.c.id_usuario.primary_key


def test_usuario_repository_creates_uuid_and_supports_lookup_and_optimistic_hash_update() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    repository = UsuarioRepository(engine)

    created = repository.crear(
        "0001234567", "Ana", "ana@example.test", "+573001234567", "pbkdf2$old"
    )
    UUID(created.id_usuario)

    assert created.id_usuario != created.identificacion
    assert repository.buscar_por_id(created.id_usuario) == created
    assert repository.buscar_por_identificador("0001234567")[0].id_usuario == created.id_usuario
    assert (
        repository.buscar_por_identificador("ANA@EXAMPLE.TEST")[0].id_usuario
        == created.id_usuario
    )
    new_hash = "pbkdf2$new"
    assert (
        repository.actualizar_hash(created.id_usuario, new_hash, "not-the-current-hash") is False
    )
    assert repository.actualizar_hash(created.id_usuario, new_hash, "pbkdf2$old") is True
    fetched = repository.buscar_por_id(created.id_usuario)
    assert fetched is not None
    assert fetched.password_hash == new_hash
    engine.dispose()


def test_unique_identificacion_conflict_is_a_domain_error() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    repository = UsuarioRepository(engine)
    repository.crear("0001234567", "Ana", None, None, "pbkdf2$one")

    with pytest.raises(IdentificadorDuplicado) as error:
        repository.crear("0001234567", "Beto", None, None, "pbkdf2$two")

    assert error.value.campo == "identificacion"
    engine.dispose()


def test_registration_schema_accepts_legacy_identifier_alias_and_forbids_mass_assignment() -> None:
    record = RegistroUsuario(
        idUsuario="0001234567",
        nombre="Ana",
        correo=None,
        telefono=None,
        contrasena="secreto-de-prueba",
    )

    assert record.identificacion == "0001234567"
    with pytest.raises(ValidationError):
        RegistroUsuario(
            identificacion="0001234567",
            nombre="Ana",
            correo=None,
            telefono=None,
            contrasena="secreto-de-prueba",
            googleSubject="forbidden",
        )
