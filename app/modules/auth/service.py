"""Login rules, uniform credential failures, and opportunistic password migration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.modules.auth.errors import AuthFailure, ErrorCode
from app.modules.auth.passwords import PasswordVerifier
from app.modules.auth.repository import AuthUser, UserRepository
from app.modules.auth.sessions import SessionRepository
from app.modules.auth.tokens import AccessToken, SessionToken, TokenService
from app.shared.config import Settings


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
    ) -> None:
        self._users = users
        self._passwords = passwords
        self._tokens = tokens
        self.settings = settings
        self._sessions = sessions

    def login(self, identifier: str, password: str) -> LoginResult:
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
            self._reject(reason)
        if len(valid) > 1:
            self._reject(ErrorCode.AMBIGUOUS_USER)

        user, should_rehash = valid[0]
        if not user.activo:
            self._reject(ErrorCode.USER_INACTIVE)
        if should_rehash:
            replacement = self._passwords.hash_password(password)
            self._users.update_password(user.id_usuario, replacement)
            user.password_hash = replacement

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
        return LoginResult(user=user, token=token, refresh_token=refresh)

    @staticmethod
    def _reject(reason: ErrorCode) -> None:
        raise AuthFailure(reason)
