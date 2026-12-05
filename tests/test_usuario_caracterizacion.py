"""Characterization of the Spring user login and initial-registration contract."""

from __future__ import annotations

import time
import uuid
from datetime import date
from http.cookies import SimpleCookie

import jwt
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.auth.router import get_auth_service, get_session_service
from app.modules.auth.service import AuthService
from app.modules.auth.sessions import RefreshFamily, SessionService
from app.modules.auth.tokens import TokenService
from app.modules.usuarios.api import (
    IdentificadorDuplicado,
    PasswordVerifier,
    Usuario,
    UsuarioRegistroInvalido,
    get_usuarios_api,
)
from app.shared.config import Settings

SIGNING_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
RAW_SECRET = b"0123456789abcdef0123456789abcdef"
TEST_CREDENTIAL = "Prueba-segura-123"


class MemoryUsers:
    def __init__(self, users: list[Usuario] | None = None) -> None:
        self.users = users or []
        self.sessions: MemorySessions | None = None

    def buscar_por_identificador(self, identifier: str) -> list[Usuario]:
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

    def actualizar_hash(
        self, user_id: str, password_hash: str, old_hash: str | None = None
    ) -> bool:
        user = next(user for user in self.users if user.id_usuario == user_id)
        if old_hash is not None and user.password_hash != old_hash:
            return False
        user.password_hash = password_hash
        return True

    def crear(
        self, identification: str | None, name: str, email: str | None,
        phone: str | None, password_hash: str,
    ) -> Usuario:
        conflicts = self.registration_conflict(identification, email, phone)
        if conflicts:
            from app.modules.usuarios.api import IdentificadorDuplicado

            raise IdentificadorDuplicado(conflicts)
        created = Usuario(
            str(uuid.uuid4()), identification, name, email, phone, password_hash,
            date.today(),
        )
        self.users.append(created)
        return created

    def registrar(
        self, identification: str, name: str, email: str | None,
        phone: str | None, password: str,
    ) -> Usuario:
        identification = identification.strip()
        name = name.strip()
        if not identification:
            raise UsuarioRegistroInvalido(400, "Identificación obligatoria", "identificacion")
        if not name:
            raise UsuarioRegistroInvalido(400, "Nombre obligatorio", "nombre")
        if len(password) < 8:
            raise UsuarioRegistroInvalido(400, "Contraseña demasiado corta", "contrasena")
        try:
            return self.crear(
                identification,
                name,
                email.strip().lower() if email and email.strip() else None,
                phone.strip() if phone and phone.strip() else None,
                PasswordVerifier().hash_password(password),
            )
        except IdentificadorDuplicado as error:
            field = "idUsuario" if error.campo == "identificacion" else error.campo
            raise UsuarioRegistroInvalido(409, "Dato duplicado", field) from error

    def registration_conflict(
        self, identification: str | None, email: str | None, phone: str | None
    ) -> str | None:
        for user in self.users:
            if identification and user.identificacion == identification:
                return "identificacion"
            if email and user.correo and user.correo.casefold() == email.casefold():
                return "correo"
            if phone and user.telefono == phone:
                return "telefono"
        return None

    def hay_usuarios_registrados(self) -> bool:
        return bool(self.users)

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


class MemorySessions:
    def __init__(self, users: MemoryUsers) -> None:
        self.users = users
        self.families: dict[str, RefreshFamily] = {}

    def create_family(
        self, family_id: str, user_id: str, refresh_hash: str,
        credential_version: int, absolute_expiration: int,
    ) -> None:
        self.families[family_id] = RefreshFamily(
            family_id, user_id, refresh_hash, None, None, absolute_expiration, False,
            credential_version,
        )

    def get_family(self, family_id: str) -> RefreshFamily | None:
        return self.families.get(family_id)

    def rotate_family(
        self, family_id: str, old_hash: str, new_hash: str, now: int, grace_seconds: int
    ) -> str:
        return "unknown"

    def revoke_family(self, family_id: str) -> None:
        family = self.families.get(family_id)
        if family:
            self.families[family_id] = RefreshFamily(
                family.family_id, family.user_id, family.current_hash, family.previous_hash,
                family.used_at, family.absolute_expiration, True, family.credential_version,
            )

    def get_user(self, user_id: str) -> Usuario | None:
        return next((user for user in self.users.users if user.id_usuario == user_id), None)

    def cleanup(self, now: int) -> int:
        return 0


def make_client(repository: MemoryUsers) -> tuple[TestClient, PasswordVerifier]:
    settings = Settings(_env_file=None).model_copy(
        update={
            "jwt_secret": SIGNING_KEY,
            "jwt_access_seconds": 900,
            "jwt_absolute_seconds": 28_800,
            "jwt_cookie_secure": True,
            "jwt_cookie_same_site": "Lax",
        }
    )
    passwords = PasswordVerifier()
    sessions = MemorySessions(repository)
    repository.sessions = sessions
    tokens = TokenService(settings)
    auth = AuthService(repository, passwords, tokens, settings, sessions)
    application = create_app(settings=settings)
    application.dependency_overrides[get_auth_service] = lambda: auth
    application.dependency_overrides[get_usuarios_api] = lambda: repository
    application.dependency_overrides[get_session_service] = lambda: SessionService(
        sessions, tokens, settings
    )
    return TestClient(application, raise_server_exceptions=False), passwords


def make_user(password_hash: str) -> Usuario:
    return Usuario(
        id_usuario="1101383776",
        identificacion="1101383776",
        nombre="Ana Caracterización",
        correo="ana@example.com",
        telefono="+573001234567",
        password_hash=password_hash,
        fecha_creacion=date(2026, 1, 2),
    )


def login(client: TestClient, identifier: str, password: str = TEST_CREDENTIAL):
    return client.post(
        "/usuario/login",
        json={"identificador": identifier, "contrasena": password},
    )


def spring_access_token(user_id: str) -> str:
    now = int(time.time())
    expires = now + 3600
    return jwt.encode(
        {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": expires,
            "expiraEn": expires * 1000,
            "actividad": now * 1000,
        },
        RAW_SECRET,
        algorithm="HS256",
    )


def test_login_accepts_id_email_phone_and_name_and_sets_spring_compatible_cookie() -> None:
    passwords = PasswordVerifier()
    user = make_user(passwords.hash_password(TEST_CREDENTIAL))
    client, _ = make_client(MemoryUsers([user]))

    for identifier in (user.id_usuario, user.correo, user.telefono, user.nombre):
        response = login(client, identifier)

        assert response.status_code == 200
        assert response.json()["tipo"] == "exito"
        assert response.json()["datos"]["idUsuario"] == user.id_usuario
        assert "contrasena" not in response.text
        cookies = SimpleCookie()
        cookies.load("\n".join(response.headers.get_list("set-cookie")))
        cookie = cookies["FINAPP_AUTH"]
        assert cookie["httponly"]
        assert cookie["secure"]
        assert cookie["max-age"] == "900"
        claims = jwt.decode(cookie.value, RAW_SECRET, algorithms=["HS256"])
        assert claims["sub"] == user.id_usuario
        assert claims["tipo"] == "access"


def test_wrong_password_keeps_the_generic_unauthorized_response() -> None:
    passwords = PasswordVerifier()
    client, _ = make_client(MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))]))

    response = login(client, "1101383776", "incorrecta")

    assert response.status_code == 401
    assert response.json()["tipo"] == "error"
    assert response.json()["mensaje"] == "Credenciales incorrectas"
    assert response.json()["datos"]["code"] == "AUTH_INVALID_CREDENTIALS"
    assert "set-cookie" not in response.headers


def test_active_user_is_taken_from_the_signed_token_not_a_requested_user_id() -> None:
    passwords = PasswordVerifier()
    first = make_user(passwords.hash_password(TEST_CREDENTIAL))
    second = Usuario(
        "another-user", "another-id", "Beto", "beto@example.test", None,
        passwords.hash_password(TEST_CREDENTIAL),
        date(2026, 1, 2),
    )
    client, _ = make_client(MemoryUsers([first, second]))
    login_response = login(client, first.id_usuario)
    cookies = SimpleCookie()
    cookies.load("\n".join(login_response.headers.get_list("set-cookie")))
    client.cookies.set("FINAPP_AUTH", cookies["FINAPP_AUTH"].value)

    response = client.get(
        "/usuario/activo",
        params={"idUsuario": second.id_usuario},
    )

    assert response.status_code == 200
    assert response.json()["datos"]["idUsuario"] == first.id_usuario
    assert response.json()["datos"]["idUsuario"] != second.id_usuario


def test_spring_issued_access_token_is_accepted_and_revoked_by_logout() -> None:
    passwords = PasswordVerifier()
    user = make_user(passwords.hash_password(TEST_CREDENTIAL))
    client, _ = make_client(MemoryUsers([user]))
    token = spring_access_token(user.id_usuario)
    client.cookies.set("FINAPP_AUTH", token)

    active_response = client.get("/usuario/activo")
    logout_response = client.post("/usuario/logout")
    client.cookies.set("FINAPP_AUTH", token)
    revoked_response = client.get("/usuario/activo")

    assert active_response.status_code == 200
    assert active_response.json()["datos"]["idUsuario"] == user.id_usuario
    assert logout_response.status_code == 200
    assert revoked_response.status_code == 401


def test_inactive_access_token_is_rejected_and_expired_cookie_is_cleared() -> None:
    passwords = PasswordVerifier()
    repository = MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))])
    client, _ = make_client(repository)
    login_response = login(client, "1101383776")
    cookies = SimpleCookie()
    cookies.load("\n".join(login_response.headers.get_list("set-cookie")))
    claims = jwt.decode(
        cookies["FINAPP_AUTH"].value,
        RAW_SECRET,
        algorithms=["HS256"],
        options={"verify_exp": False},
    )
    expiration = int(time.time()) - 60
    expired = jwt.encode(
        {
            "sub": claims["sub"],
            "jti": str(uuid.uuid4()),
            "iat": expiration - 900,
            "exp": expiration,
            "tipo": "access",
            "fam": claims["fam"],
            "expiraEn": expiration * 1000,
        },
        RAW_SECRET,
        algorithm="HS256",
    )

    client.cookies.set("FINAPP_AUTH", expired)
    response = client.get("/usuario/activo")

    assert response.status_code == 401
    assert response.json()["datos"]["code"] == "AUTH_SESSION_EXPIRED"
    assert any(
        "FINAPP_AUTH=" in value and "Max-Age=0" in value
        for value in response.headers.get_list("set-cookie")
    )


def test_absolute_session_expiration_rejects_an_unexpired_access_token() -> None:
    passwords = PasswordVerifier()
    repository = MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))])
    client, _ = make_client(repository)
    login_response = login(client, "1101383776")
    cookies = SimpleCookie()
    cookies.load("\n".join(login_response.headers.get_list("set-cookie")))
    claims = jwt.decode(cookies["FINAPP_AUTH"].value, RAW_SECRET, algorithms=["HS256"])
    assert repository.sessions is not None
    family_id = str(claims["fam"])
    family = repository.sessions.families[family_id]
    repository.sessions.families[family_id] = RefreshFamily(
        family.family_id, family.user_id, family.current_hash, family.previous_hash,
        family.used_at, int(time.time()) - 1, family.revoked, family.credential_version,
    )

    response = client.get("/usuario/activo")

    assert response.status_code == 401
    assert response.json()["datos"]["code"] == "AUTH_SESSION_EXPIRED"


def test_logout_revokes_the_session_family_and_expires_the_cookie() -> None:
    passwords = PasswordVerifier()
    repository = MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))])
    client, _ = make_client(repository)
    login_response = login(client, "1101383776")
    cookies = SimpleCookie()
    cookies.load("\n".join(login_response.headers.get_list("set-cookie")))
    access_cookie = cookies["FINAPP_AUTH"].value
    claims = jwt.decode(access_cookie, RAW_SECRET, algorithms=["HS256"])
    client.cookies.set("FINAPP_AUTH", access_cookie)

    logout_response = client.post("/usuario/logout")
    client.cookies.set("FINAPP_AUTH", access_cookie)
    active_response = client.get("/usuario/activo")

    assert logout_response.status_code == 200
    assert any(
        "FINAPP_AUTH=" in value and "Max-Age=0" in value
        for value in logout_response.headers.get_list("set-cookie")
    )
    assert repository.sessions is not None
    assert repository.sessions.families[str(claims["fam"])].revoked is True
    assert active_response.status_code == 401


def test_login_without_registered_users_guides_the_first_registration() -> None:
    client, _ = make_client(MemoryUsers())

    response = login(client, "ana")

    assert response.status_code == 200
    assert response.json() == {
        "tipo": "aviso",
        "mensaje": "Aún no hay cuentas registradas. Crea una cuenta para comenzar.",
        "campo": "credenciales",
        "datos": None,
    }


def test_registered_users_endpoint_reports_the_repository_state() -> None:
    passwords = PasswordVerifier()
    client, _ = make_client(MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))]))

    response = client.get("/usuario/hay-registrados")

    assert response.status_code == 200
    assert response.json()["datos"]["hayUsuarios"] is True


def test_registered_users_endpoint_reports_false_when_the_table_is_empty() -> None:
    client, _ = make_client(MemoryUsers())

    response = client.get("/usuario/hay-registrados")

    assert response.status_code == 200
    assert response.json()["datos"]["hayUsuarios"] is False


def test_registration_keeps_password_out_of_response_and_stores_a_verifiable_hash() -> None:
    repository = MemoryUsers()
    client, passwords = make_client(repository)

    response = client.post(
        "/usuario",
        json={
            "idUsuario": "1101383776",
            "nombre": "Ana Caracterización",
            "correo": "ANA@example.com",
            "telefono": "+573001234567",
            "contrasena": TEST_CREDENTIAL,
        },
    )

    assert response.status_code == 201
    assert "contrasena" not in response.text
    assert len(response.json()["idUsuario"]) == 36
    assert repository.users[0].identificacion == "1101383776"
    assert repository.users[0].password_hash.startswith("pbkdf2$")
    assert passwords.verify_and_check(TEST_CREDENTIAL, repository.users[0].password_hash)[0] is True


def test_spring_pbkdf2_hash_is_verified_and_can_be_written_in_compatible_format() -> None:
    passwords = PasswordVerifier()
    stored = passwords.hash_pbkdf2(TEST_CREDENTIAL, salt=bytes(range(16)))

    assert stored.startswith("pbkdf2$")
    assert passwords.verify_and_check(TEST_CREDENTIAL, stored) == (True, False)
    assert passwords.verify_and_check("otra", stored) == (False, False)


def test_registration_reports_duplicate_id_email_and_phone_fields() -> None:
    passwords = PasswordVerifier()
    client, _ = make_client(MemoryUsers([make_user(passwords.hash_password(TEST_CREDENTIAL))]))
    cases = [
            ("1101383776", "ana-nueva@example.com", "+573009998877", "idUsuario"),
            ("1101383777", "ANA@example.com", "+573009998877", "correo"),
            ("1101383778", "ana-nueva@example.com", "+573001234567", "telefono"),
    ]

    for user_id, email, phone, field in cases:
        response = client.post(
            "/usuario",
            json={
                "idUsuario": user_id,
                "nombre": "Ana Nueva",
                "correo": email,
                "telefono": phone,
                "contrasena": TEST_CREDENTIAL,
            },
        )

        assert response.status_code == 409
        assert response.json()["campo"] == field
        assert response.json()["mensaje"]
        assert "contrasena" not in response.text

