"""Login rules, uniform credential failures, and opportunistic password migration."""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass

from app.modules.auth.errors import AuthFailure, ErrorCode, RegistrationFailure
from app.modules.auth.passwords import PasswordVerifier
from app.modules.auth.rate_limit import LoginRateLimiter
from app.modules.auth.repository import AuthUser, UserRepository
from app.modules.auth.sessions import SessionRepository
from app.modules.auth.tokens import AccessToken, SessionToken, TokenService
from app.shared.config import Settings

logger = logging.getLogger("finapp.auth.password_metrics")
_VALID_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_VALID_PHONE = re.compile(r"^\+?\d{7,15}$")


@dataclass(frozen=True)
class LoginResult:
    user: AuthUser
    token: AccessToken
    refresh_token: SessionToken


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        passwords: PasswordVerifier,
        tokens: TokenService,
        settings: Settings,
        sessions: SessionRepository | None = None,
        rate_limiter: LoginRateLimiter | None = None,
    ) -> None:
        self._users = users
        self._passwords = passwords
        self._tokens = tokens
        self.settings = settings
        self._sessions = sessions
        self._rate_limiter = rate_limiter

    def has_registered_users(self) -> bool:
        has_registered = getattr(self._users, "has_registered_users", None)
        return bool(has_registered()) if callable(has_registered) else True

    def login(self, identifier: str, password: str, client_ip: str = "127.0.0.1") -> LoginResult:
        if self._rate_limiter is not None:
            self._rate_limiter.check(identifier, client_ip)
        self._retire_legacy_support_if_empty()
        candidates = self._users.find_candidates(identifier)
        valid: list[tuple[AuthUser, bool]] = []
        for candidate in candidates:
            is_valid, should_rehash = self._passwords.verify_and_check(
                password,
                candidate.password_hash,
            )
            if is_valid:
                valid.append((candidate, should_rehash))

        # Failed logins always pay for Argon2id work, including unknown/inactive accounts.
        if len(valid) != 1 or not valid[0][0].activo:
            self._passwords.verify_dummy(password)

        if not valid:
            reason = ErrorCode.USER_NOT_FOUND if not candidates else ErrorCode.INVALID_PASSWORD
            self._record_failure(identifier, client_ip)
            self._reject(reason)
        if len(valid) > 1:
            self._record_failure(identifier, client_ip)
            self._reject(ErrorCode.AMBIGUOUS_USER)

        user, should_rehash = valid[0]
        if not user.activo:
            self._record_failure(identifier, client_ip)
            self._reject(ErrorCode.USER_INACTIVE)
        if should_rehash:
            replacement = self._passwords.hash_password(password)
            self._users.update_password(user.id_usuario, replacement)
            user.password_hash = replacement
            self._retire_legacy_support_if_empty()

        family_id = str(uuid.uuid4())
        token = self._tokens.issue_access(user.id_usuario, family_id)
        refresh = self._tokens.issue_refresh(
            user.id_usuario,
            family_id,
            user.credential_version,
            token.absolute_expiration_ms // 1000,
            self.settings.jwt_refresh_inactivity_seconds,
        )
        if self._sessions is not None:
            self._sessions.create_family(
                family_id,
                user.id_usuario,
                self._tokens.hash_refresh(refresh.value),
                user.credential_version,
                token.absolute_expiration_ms // 1000,
            )
        if self._rate_limiter is not None:
            self._rate_limiter.succeeded(identifier, client_ip)
        return LoginResult(user=user, token=token, refresh_token=refresh)

    def register(
        self,
        user_id: str,
        name: str,
        email: str | None,
        phone: str | None,
        password: str,
    ) -> AuthUser:
        normalized_id = user_id.strip()
        normalized_name = name.strip()
        if not normalized_id:
            raise RegistrationFailure(400, "La identificación es obligatoria.", "idUsuario")
        if len(normalized_id) > 36:
            raise RegistrationFailure(
                400, "La identificación no puede superar 36 caracteres.", "idUsuario"
            )
        if not normalized_name:
            raise RegistrationFailure(400, "El nombre es obligatorio.", "nombre")
        if len(normalized_name) > 100:
            raise RegistrationFailure(400, "El nombre no puede superar 100 caracteres.", "nombre")
        if not password.strip() or len(password) < 8:
            raise RegistrationFailure(
                400, "La contraseña debe tener al menos 8 caracteres.", "contrasena"
            )
        if len(password) > 128:
            raise RegistrationFailure(
                400, "La contraseña no puede superar 128 caracteres.", "contrasena"
            )

        normalized_email = email.strip().lower() if email and email.strip() else None
        if normalized_email and (
            len(normalized_email) > 255 or not _VALID_EMAIL.fullmatch(normalized_email)
        ):
            raise RegistrationFailure(400, "Ingresa un correo electrónico válido.", "correo")
        normalized_phone = self._normalize_phone(phone)
        if normalized_phone and not _VALID_PHONE.fullmatch(normalized_phone):
            raise RegistrationFailure(
                400, "Ingresa un teléfono válido con al menos 7 dígitos.", "telefono"
            )

        conflict = self._users.registration_conflict(
            normalized_id, normalized_email, normalized_phone
        )
        if conflict:
            messages = {
                "idUsuario": "Ya existe un usuario con esta identificación.",
                "correo": "Ya existe una cuenta con este correo.",
                "telefono": "Ya existe una cuenta con este teléfono.",
            }
            raise RegistrationFailure(409, messages[conflict], conflict)
        password_hash = self._passwords.hash_password(password)
        return self._users.create_user(
            normalized_id, normalized_name, normalized_email, normalized_phone, password_hash
        )

    def _retire_legacy_support_if_empty(self) -> int | None:
        if not self._passwords.legacy_support_enabled:
            return 0
        counter = getattr(self._users, "legacy_password_count", None)
        if not callable(counter):
            return None
        remaining = int(counter())
        logger.info(
            "legacy_passwords_remaining",
            extra={"legacy_passwords_remaining": remaining},
        )
        if remaining == 0:
            self._passwords.disable_legacy_support()
        return remaining

    @staticmethod
    def _normalize_phone(phone: str | None) -> str | None:
        if not phone or not phone.strip():
            return None
        value = phone.strip()
        if re.fullmatch(r"^[+\d\s().-]+$", value):
            return re.sub(r"[\s().-]", "", value)
        return value

    def _record_failure(self, identifier: str, client_ip: str) -> None:
        if self._rate_limiter is not None:
            self._rate_limiter.failed(identifier, client_ip)

    @staticmethod
    def _reject(reason: ErrorCode) -> None:
        raise AuthFailure(reason)


def report_legacy_password_metric() -> int:
    """Emit a structured gauge event without exposing users or password data."""
    from app.modules.auth.repository import get_user_repository

    count = get_user_repository().legacy_password_count()
    logger.info("legacy_passwords_remaining", extra={"legacy_passwords_remaining": count})
    return count
