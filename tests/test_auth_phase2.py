"""TDD coverage for the first FastAPI authentication slice."""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from http.cookies import SimpleCookie
from threading import Lock

import jwt
import pytest
from fastapi.testclient import TestClient
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy import create_engine, text

from app.main import create_app
from app.modules.auth.errors import ErrorCode
from app.modules.auth.router import get_auth_service
from app.modules.auth.service import AuthService
from app.modules.auth.tokens import TokenService
from app.modules.usuarios.api import PasswordVerifier, Usuario
from app.modules.usuarios.repository import UsuarioRepository
from app.shared.config import Settings

TEST_SIGNING_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
RAW_SECRET = b"0123456789abcdef0123456789abcdef"
VALID_CREDENTIAL = "Clave-segura-123"


class MemoryUsers:
    def __init__(self, users: list[Usuario] | None = None, failure: Exception | None = None):
        self.users = users or []
        self.failure = failure
        self.lookups = 0

    def buscar_por_identificador(self, identifier: str) -> list[Usuario]:
        self.lookups += 1
        if self.failure:
            raise self.failure
        normalized = identifier.strip().casefold()
        return [
            user
            for user in self.users
            if normalized
            in {
                user.id_usuario.casefold(),
                (user.identificacion or "").casefold(),
                user.nombre.casefold(),
                (user.correo or "").casefold(),
                user.telefono or "",
            }
        ]

    def hay_usuarios_registrados(self) -> bool:
        if self.failure:
            raise self.failure
        return bool(self.users)

    def actualizar_hash(
        self, user_id: str, password_hash: str, old_hash: str | None = None
    ) -> bool:
        for user in self.users:
            if user.id_usuario == user_id and (
                old_hash is None or user.password_hash == old_hash
            ):
                user.password_hash = password_hash
                return True
        return False

    def crear(
        self, identification: str | None, name: str, email: str | None,
        phone: str | None, password_hash: str,
    ) -> Usuario:
        created = Usuario(
            str(uuid.uuid4()), identification, name, email, phone,
            password_hash, date.today(),
        )
        self.users.append(created)
        return created

    def buscar_por_id(self, user_id: str) -> Usuario | None:
        return next((user for user in self.users if user.id_usuario == user_id), None)

    def contar_hashes_legacy(self) -> int:
        return sum(not user.password_hash.startswith("$argon2") for user in self.users)

    def contar_hashes_por_formato(self) -> dict[str, int]:
        return {
            "argon2id": sum(user.password_hash.startswith("$argon2id$") for user in self.users),
            "argon2_other": sum(
                user.password_hash.startswith("$argon2")
                and not user.password_hash.startswith("$argon2id$")
                for user in self.users
            ),
            "pbkdf2": sum(user.password_hash.startswith("pbkdf2$") for user in self.users),
            "bcrypt": sum(user.password_hash.startswith("$2") for user in self.users),
            "legacy": sum(
                not user.password_hash.startswith(("$argon2", "pbkdf2$", "$2"))
                for user in self.users
            ),
        }


def make_client(repository: MemoryUsers, *, write_format: str | None = None):
    settings = Settings(_env_file=None).model_copy(
        update={
            "jwt_secret": TEST_SIGNING_KEY,
            "jwt_access_seconds": 900,
            "jwt_absolute_seconds": 28_800,
            "jwt_cookie_secure": True,
            "jwt_cookie_same_site": "Lax",
        }
    )
    passwords = PasswordVerifier(write_format=write_format)
    service = AuthService(repository, passwords, TokenService(settings), settings)
    application = create_app(settings=settings)
    application.dependency_overrides[get_auth_service] = lambda: service
    return TestClient(application, raise_server_exceptions=False), service, passwords


def user(
    password_hash: str, *, user_id: str = "u-1", name: str = "Ana", active: bool = True
) -> Usuario:
    return Usuario(
        id_usuario=user_id,
        identificacion=user_id,
        nombre=name,
        correo=f"{user_id}@example.test",
        telefono="+573001234567",
        password_hash=password_hash,
        fecha_creacion=date(2026, 1, 2),
        activo=active,
        credential_version=0,
    )


def post_login(client: TestClient, identifier: str, password: str = VALID_CREDENTIAL):
    return client.post(
        "/usuario/login",
        json={"identificador": identifier, "contrasena": password},
        headers={"X-Request-ID": "phase2-test-request"},
    )


def test_four_credential_failures_have_same_public_response_and_similar_timing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    passwords = PasswordVerifier()
    encoded = passwords.hash_password(VALID_CREDENTIAL)
    users = [
        user(encoded, user_id="wrong-pass"),
        user(encoded, user_id="inactive", active=False),
        user(encoded, user_id="ambiguous-a", name="Nombre compartido"),
        user(encoded, user_id="ambiguous-b", name="Nombre compartido"),
    ]
    client, _, _ = make_client(MemoryUsers(users))
    cases = [
        ("wrong-pass", "otra-clave"),
        ("no-existe", VALID_CREDENTIAL),
        ("inactive", VALID_CREDENTIAL),
        ("Nombre compartido", VALID_CREDENTIAL),
    ]

    responses = []
    durations = []
    for identifier, password in cases:
        started = time.perf_counter()
        response = post_login(client, identifier, password)
        durations.append(time.perf_counter() - started)
        responses.append(response)

    assert [response.status_code for response in responses] == [401] * 4
    assert all("set-cookie" not in response.headers for response in responses)
    assert all(response.headers["cache-control"] == "no-store" for response in responses)
    public = [
        (response.json()["tipo"], response.json()["mensaje"], response.json()["datos"]["code"])
        for response in responses
    ]
    assert len(set(public)) == 1
    assert public[0] == ("error", "Credenciales incorrectas", "AUTH_INVALID_CREDENTIALS")
    assert max(durations) - min(durations) < 1.5
    logged_reasons = {getattr(record, "reason_code", None) for record in caplog.records}
    assert {
        ErrorCode.INVALID_PASSWORD.value,
        ErrorCode.USER_NOT_FOUND.value,
        ErrorCode.USER_INACTIVE.value,
        ErrorCode.AMBIGUOUS_USER.value,
    } <= logged_reasons


def test_auth_failure_logs_internal_reason_with_request_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    passwords = PasswordVerifier()
    client, _, _ = make_client(MemoryUsers([user(passwords.hash_password(VALID_CREDENTIAL))]))

    response = post_login(client, "u-1", "clave-incorrecta")

    assert response.status_code == 401
    assert any(
        getattr(record, "reason_code", None) == ErrorCode.INVALID_PASSWORD.value
        and getattr(record, "request_id", None) == "phase2-test-request"
        for record in caplog.records
    )


def test_login_legacy_plain_password_succeeds_and_rehashes_to_spring_compatible_pbkdf2() -> None:
    repository = MemoryUsers([user(VALID_CREDENTIAL)])
    client, _, _ = make_client(repository)

    response = post_login(client, "u-1")

    assert response.status_code == 200
    stored = repository.users[0].password_hash
    assert stored.startswith("pbkdf2$")


def test_login_with_pbkdf2_hash_succeeds_without_rehashing() -> None:
    passwords = PasswordVerifier()
    repository = MemoryUsers([user(passwords.hash_pbkdf2(VALID_CREDENTIAL, salt=bytes(range(16))))])
    client, _, _ = make_client(repository)

    response = post_login(client, "u-1")

    assert response.status_code == 200
    assert repository.users[0].password_hash.startswith("pbkdf2$")


def test_password_verifier_rejects_malformed_hashes() -> None:
    passwords = PasswordVerifier()

    assert passwords.verify_and_check(VALID_CREDENTIAL, "pbkdf2$not-base64$bad") == (
        False,
        False,
    )
    assert passwords.verify_and_check(VALID_CREDENTIAL, "$argon2id$malformed") == (False, False)


def test_spring_bcrypt_hash_verifies_and_is_rewritten_using_the_transition_format() -> None:
    passwords = PasswordVerifier()
    stored = BcryptHasher().hash(VALID_CREDENTIAL)

    assert passwords.verify_and_check(VALID_CREDENTIAL, stored) == (True, True)
    assert passwords.verify_and_check("incorrecta", stored) == (False, False)


def test_argon2id_writes_only_when_the_explicit_switch_is_enabled() -> None:
    default_writer = PasswordVerifier()
    argon_writer = PasswordVerifier(write_format="argon2id")

    assert default_writer.hash_password(VALID_CREDENTIAL).startswith("pbkdf2$")
    assert argon_writer.hash_password(VALID_CREDENTIAL).startswith("$argon2id$")


def test_login_rehashes_legacy_password_to_argon2id_when_enabled() -> None:
    repository = MemoryUsers([user(VALID_CREDENTIAL)])
    client, _, passwords = make_client(repository, write_format="argon2id")

    response = post_login(client, "u-1")

    assert response.status_code == 200
    stored = repository.users[0].password_hash
    assert stored.startswith("$argon2id$")
    assert passwords.verify_and_check(VALID_CREDENTIAL, stored) == (True, False)
    assert passwords.legacy_support_enabled is False


def test_argon2_hashing_respects_the_configured_concurrency_limit() -> None:
    passwords = PasswordVerifier(write_format="argon2id", max_concurrency=1)
    second_passwords = PasswordVerifier(write_format="argon2id", max_concurrency=1)
    lock = Lock()
    active = 0
    maximum_active = 0

    class SlowHasher:
        def hash(self, password: str) -> str:
            nonlocal active, maximum_active
            with lock:
                active += 1
                maximum_active = max(maximum_active, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return "encoded"

    passwords._argon2 = SlowHasher()  # type: ignore[assignment]
    second_passwords._argon2 = passwords._argon2
    verifiers = [passwords, second_passwords] * 2
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda verifier: verifier.hash_password("secret"), verifiers))

    assert results == ["encoded"] * 4
    assert maximum_active == 1


def test_login_success_sets_contract_response_hs256_cookie_and_no_store() -> None:
    passwords = PasswordVerifier()
    repository = MemoryUsers([user(passwords.hash_password(VALID_CREDENTIAL))])
    client, _, _ = make_client(repository)

    response = post_login(client, "u-1")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"] == "phase2-test-request"
    payload = response.json()
    assert payload["tipo"] == "exito"
    assert payload["datos"] == {
        "idUsuario": "u-1",
        "identificacion": "u-1",
        "nombre": "Ana",
        "fechaCreacion": "2026-01-02",
        "correo": "u-1@example.test",
        "telefono": "+573001234567",
    }

    cookie = SimpleCookie()
    cookie.load("\n".join(response.headers.get_list("set-cookie")))
    auth_cookie = cookie["FINAPP_AUTH"]
    assert auth_cookie["httponly"]
    assert auth_cookie["secure"]
    assert auth_cookie["samesite"].lower() == "lax"
    assert auth_cookie["path"] == "/"
    assert auth_cookie["max-age"] == "900"
    claims = jwt.decode(auth_cookie.value, RAW_SECRET, algorithms=["HS256"])
    assert claims["sub"] == "u-1"
    assert claims["tipo"] == "access"
    assert claims["fam"]
    assert claims["jti"]
    assert claims["expiraEn"] > claims["exp"]
    assert claims["exp"] - claims["iat"] <= 900


def test_validation_errors_are_400_forbidden_extra_and_length_limited() -> None:
    client, _, _ = make_client(MemoryUsers())
    response = client.post("/usuario/login", json={"identificador": "", "contrasena": "x"})

    assert response.status_code == 400
    assert response.json()["datos"]["code"] == "VALIDATION_ERROR"
    assert "identificador" in response.json()["datos"]["campos"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"] == response.json()["datos"]["request_id"]

    extra = client.post(
        "/usuario/login",
        json={"identificador": "ana", "contrasena": "clave", "extra": "no"},
    )
    assert extra.status_code == 400
    assert extra.json()["datos"]["code"] == "VALIDATION_ERROR"

    too_long = client.post(
        "/usuario/login",
        json={"identificador": "ana", "contrasena": "x" * 129},
    )
    assert too_long.status_code == 400
    assert too_long.json()["datos"]["code"] == "VALIDATION_ERROR"

    identifier_too_long = client.post(
        "/usuario/login",
        json={"identificador": "a" * 256, "contrasena": "clave"},
    )
    assert identifier_too_long.status_code == 400
    assert identifier_too_long.json()["datos"]["code"] == "VALIDATION_ERROR"


def test_jwt_secret_must_be_base64_and_at_least_256_bits() -> None:
    settings = Settings(_env_file=None).model_copy(update={"jwt_secret": "c2hvcnQ="})
    with pytest.raises(ValueError, match="256 bits"):
        TokenService(settings)

    settings = Settings(_env_file=None).model_copy(update={"jwt_secret": "not-base64%%%"})
    with pytest.raises(ValueError, match="Base64"):
        TokenService(settings)


def test_unhandled_error_is_redacted_and_contains_request_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, _, _ = make_client(MemoryUsers(failure=RuntimeError("database password is secret")))

    response = post_login(client, "u-1")

    assert response.status_code == 500
    assert response.json()["datos"]["code"] == "INTERNAL_ERROR"
    assert response.json()["datos"]["request_id"] == "phase2-test-request"
    assert response.headers["x-request-id"] == "phase2-test-request"
    assert "database password is secret" not in response.text
    assert any(
        getattr(record, "request_id", None) == "phase2-test-request" for record in caplog.records
    )


def test_error_catalog_is_generated_from_enum() -> None:
    from pathlib import Path

    from scripts.generate_errors import render_error_catalog

    assert "AUTH_INVALID_CREDENTIALS" in render_error_catalog()
    assert "USER_NOT_FOUND" in render_error_catalog()
    assert Path("ERRORES.md").read_text(encoding="utf-8") == render_error_catalog()


def test_sqlalchemy_repository_uses_user_fields_and_updates_password() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE usuario (
                    id_usuario TEXT PRIMARY KEY,
                    identificacion TEXT,
                    nombre TEXT NOT NULL,
                    correo TEXT,
                    telefono TEXT,
                    contrasena TEXT NOT NULL,
                    fecha_creacion DATE NOT NULL,
                    activo INTEGER NOT NULL,
                    credential_version INTEGER NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO usuario
                    (id_usuario, identificacion, nombre, correo, telefono, contrasena,
                     fecha_creacion,
                     activo, credential_version)
                VALUES (:id, :identification, :name, :email, :phone, :password_hash,
                        :created, :active, :version)
                """
            ),
            {
                "id": "1101383776",
                "identification": "1101383776",
                "name": "Ana Pérez",
                "email": "ana@example.test",
                "phone": "+573001234567",
                "password_hash": "legacy",
                "created": "2026-01-02",
                "active": 1,
                "version": 0,
            },
        )
    repository = UsuarioRepository(engine)

    assert repository.buscar_por_identificador("1101383776")[0].id_usuario == "1101383776"
    assert repository.buscar_por_identificador("ANA@EXAMPLE.TEST")[0].correo == "ana@example.test"
    assert repository.buscar_por_identificador("ana pérez")[0].nombre == "Ana Pérez"
    assert repository.buscar_por_identificador("+57 (300) 123-4567")[0].telefono == "+573001234567"
    assert repository.buscar_por_identificador("1101383776' OR 1=1 --") == []

    assert repository.contar_hashes_por_formato()["legacy"] == 1
    repository.actualizar_hash("1101383776", "pbkdf2$salt$hash", "legacy")
    with engine.connect() as connection:
        stored = connection.execute(
            text("SELECT contrasena FROM usuario WHERE id_usuario = :user_id"),
            {"user_id": "1101383776"},
        ).scalar_one()
    assert stored == "pbkdf2$salt$hash"
    formats = repository.contar_hashes_por_formato()
    assert formats["pbkdf2"] == 1
    assert formats["legacy"] == 0
    engine.dispose()
