"""Login rules, uniform credential failures, and opportunistic password migration."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from app.modules.auth.errors import AuthFailure, ErrorCode
from app.modules.auth.rate_limit import LoginRateLimiter
from app.modules.auth.sessions import SessionRepository
from app.modules.auth.tokens import AccessToken, SessionToken, TokenService
from app.modules.usuarios.api import (
    PasswordVerifier,
    Usuario,
    UsuariosAPI,
    get_usuarios_api,
)
from app.shared.config import Settings

logger = logging.getLogger("finapp.auth.password_metrics")


@dataclass(frozen=True)
class LoginResult:
    user: Usuario
    token: AccessToken
    refresh_token: SessionToken


class AuthService:
    def __init__(
        self,
        users: UsuariosAPI,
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
        return self._users.hay_usuarios_registrados()

    def login(self, identifier: str, password: str, client_ip: str = "127.0.0.1") -> LoginResult:
        if self._rate_limiter is not None:
            self._rate_limiter.check(identifier, client_ip)
        self._retire_legacy_support_if_empty()
        candidates = self._users.buscar_por_identificador(identifier)
        valid: list[tuple[Usuario, bool]] = []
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
            if self._users.actualizar_hash(user.id_usuario, replacement, user.password_hash):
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
        identification: str,
        name: str,
        email: str | None,
        phone: str | None,
        password: str,
    ) -> Usuario:
        return self._users.registrar(identification, name, email, phone, password)

    def _retire_legacy_support_if_empty(self) -> int | None:
        if not self._passwords.legacy_support_enabled:
            return 0
        formats = self._users.contar_hashes_por_formato()
        remaining = sum(count for name, count in formats.items() if name != "argon2id")
        logger.info("password_hashes_by_format", extra={"password_hashes_by_format": formats})
        logger.info(
            "legacy_passwords_remaining",
            extra={"legacy_passwords_remaining": remaining},
        )
        if remaining == 0:
            self._passwords.disable_legacy_support()
        return remaining

    def _record_failure(self, identifier: str, client_ip: str) -> None:
        if self._rate_limiter is not None:
            self._rate_limiter.failed(identifier, client_ip)

    @staticmethod
    def _reject(reason: ErrorCode) -> None:
        raise AuthFailure(reason)


def report_legacy_password_metric() -> int:
    """Emit a structured gauge event without exposing users or password data."""
    formats = get_usuarios_api().contar_hashes_por_formato()
    count = sum(total for name, total in formats.items() if name != "argon2id")
    logger.info("password_hashes_by_format", extra={"password_hashes_by_format": formats})
    logger.info("legacy_passwords_remaining", extra={"legacy_passwords_remaining": count})
    return count
