"""Persistent refresh-family storage and session operations."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.modules.auth.errors import AuthFailure, ErrorCode
from app.modules.auth.tokens import AccessToken, SessionToken, TokenService
from app.modules.usuarios.api import Usuario, get_usuarios_api
from app.shared.config import Settings, get_settings


@dataclass(frozen=True)
class RefreshFamily:
    family_id: str
    user_id: str
    current_hash: str
    previous_hash: str | None
    used_at: int | None
    absolute_expiration: int
    revoked: bool
    credential_version: int


class TokenDenyList(Protocol):
    def revoke(self, token_id: str, expires_at: int) -> None: ...

    def contains(self, token_id: str) -> bool: ...


class InMemoryTokenDenyList:
    """Short lived revocations for stateless Spring access tokens."""

    def __init__(self) -> None:
        self._expires_at: dict[str, int] = {}
        self._lock = threading.Lock()

    def revoke(self, token_id: str, expires_at: int) -> None:
        now = int(time.time())
        with self._lock:
            expired = [key for key, expiry in self._expires_at.items() if expiry <= now]
            for key in expired:
                del self._expires_at[key]
            if expires_at > now:
                self._expires_at[token_id] = expires_at

    def contains(self, token_id: str) -> bool:
        now = int(time.time())
        with self._lock:
            expired = [key for key, expiry in self._expires_at.items() if expiry <= now]
            for key in expired:
                del self._expires_at[key]
            return self._expires_at.get(token_id, 0) > now


_token_deny_list = InMemoryTokenDenyList()


class SessionRepository(Protocol):
    def create_family(
        self,
        family_id: str,
        user_id: str,
        refresh_hash: str,
        credential_version: int,
        absolute_expiration: int,
    ) -> None: ...

    def get_family(self, family_id: str) -> RefreshFamily | None: ...

    def rotate_family(
        self, family_id: str, old_hash: str, new_hash: str, now: int, grace_seconds: int
    ) -> str: ...

    def revoke_family(self, family_id: str) -> None: ...

    def get_user(self, user_id: str) -> Usuario | None: ...

    def cleanup(self, now: int) -> int: ...


class SqlAlchemySessionRepository:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.users = get_usuarios_api()

    def create_family(
        self,
        family_id: str,
        user_id: str,
        refresh_hash: str,
        credential_version: int,
        absolute_expiration: int,
    ) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text("""INSERT INTO refresh_familia
                    (family_id, id_usuario, hash_actual, hash_anterior, used_at, created_at,
                     absolute_expires_at, revoked_at, credential_version)
                    VALUES (:family, :user, :hash, NULL, NULL, :now, :absolute, NULL, :version)"""),
                {
                    "family": family_id,
                    "user": user_id,
                    "hash": refresh_hash,
                    "now": datetime.now(UTC),
                    "absolute": datetime.fromtimestamp(absolute_expiration, UTC),
                    "version": credential_version,
                },
            )

    def get_family(self, family_id: str) -> RefreshFamily | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    text("""SELECT family_id, id_usuario, hash_actual, hash_anterior, used_at,
                          absolute_expires_at, revoked_at, credential_version
                       FROM refresh_familia WHERE family_id=:family"""),
                    {"family": family_id},
                )
                .mappings()
                .first()
            )
        return self._map(row) if row else None

    def rotate_family(
        self, family_id: str, old_hash: str, new_hash: str, now: int, grace_seconds: int
    ) -> str:
        """Lock row and atomically rotate; return current, grace, replay, or unknown."""
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    text("""SELECT hash_actual, hash_anterior, used_at, revoked_at,
                          absolute_expires_at FROM refresh_familia
                       WHERE family_id=:family FOR UPDATE"""),
                    {"family": family_id},
                )
                .mappings()
                .first()
            )
            if not row or row["revoked_at"] is not None:
                return "unknown"
            current = TokenService.constant_hash_match(str(row["hash_actual"]), old_hash)
            previous = row["hash_anterior"] and TokenService.constant_hash_match(
                str(row["hash_anterior"]), old_hash
            )
            if current:
                connection.execute(
                    text("""UPDATE refresh_familia SET hash_anterior=hash_actual,
                              hash_actual=:new_hash, used_at=:used WHERE family_id=:family"""),
                    {
                        "new_hash": new_hash,
                        "used": datetime.fromtimestamp(now, UTC),
                        "family": family_id,
                    },
                )
                return "current"
            if previous:
                used_at = row["used_at"]
                used_epoch = int(used_at.replace(tzinfo=UTC).timestamp()) if used_at else 0
                if now - used_epoch <= grace_seconds:
                    connection.execute(
                        text("""UPDATE refresh_familia SET hash_anterior=hash_actual,
                                  hash_actual=:new_hash, used_at=:used WHERE family_id=:family"""),
                        {
                            "new_hash": new_hash,
                            "used": datetime.fromtimestamp(now, UTC),
                            "family": family_id,
                        },
                    )
                    return "grace"
                connection.execute(
                    text("UPDATE refresh_familia SET revoked_at=:now WHERE family_id=:family"),
                    {"now": datetime.fromtimestamp(now, UTC), "family": family_id},
                )
                return "replay"
            return "unknown"

    def revoke_family(self, family_id: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE refresh_familia SET revoked_at=:now "
                    "WHERE family_id=:family AND revoked_at IS NULL"
                ),
                {"now": datetime.now(UTC), "family": family_id},
            )

    def get_user(self, user_id: str) -> Usuario | None:
        return self.users.buscar_por_id(user_id)

    def cleanup(self, now: int) -> int:
        with self.engine.begin() as connection:
            result = connection.execute(
                text("DELETE FROM refresh_familia WHERE absolute_expires_at < :now"),
                {"now": datetime.fromtimestamp(now, UTC)},
            )
            return result.rowcount or 0

    @staticmethod
    def _map(row: Any) -> RefreshFamily:
        values = row
        used = values["used_at"]
        absolute = values["absolute_expires_at"]
        if absolute.tzinfo is None:
            absolute = absolute.replace(tzinfo=UTC)
        return RefreshFamily(
            family_id=str(values["family_id"]),
            user_id=str(values["id_usuario"]),
            current_hash=str(values["hash_actual"]),
            previous_hash=values["hash_anterior"],
            used_at=int(used.replace(tzinfo=UTC).timestamp()) if used else None,
            absolute_expiration=int(absolute.timestamp()),
            revoked=values["revoked_at"] is not None,
            credential_version=int(values["credential_version"]),
        )


@lru_cache(maxsize=4)
def _repository(url: str) -> SqlAlchemySessionRepository:
    return SqlAlchemySessionRepository(create_engine(url, pool_pre_ping=True))


def get_session_repository() -> SessionRepository:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL no está configurada para las sesiones.")
    return _repository(url)


@dataclass(frozen=True)
class RefreshedSession:
    user: Usuario
    access: AccessToken
    refresh: SessionToken


class SessionService:
    def __init__(
        self,
        repository: SessionRepository,
        tokens: TokenService,
        settings: Settings,
        token_deny_list: TokenDenyList | None = None,
    ) -> None:
        self.repository = repository
        self.tokens = tokens
        self.settings = settings
        self.token_deny_list = token_deny_list or _token_deny_list

    def authenticate_access(self, value: str) -> tuple[Usuario, dict[str, object]]:
        try:
            claims = self.tokens.decode_allow_expired(value, "access")
        except AuthFailure:
            return self._authenticate_spring_access(value)
        family = self.repository.get_family(str(claims["fam"]))
        if family is None or family.revoked or family.user_id != str(claims.get("sub", "")):
            raise AuthFailure(ErrorCode.REVOKED)
        now = int(time.time())
        if now >= family.absolute_expiration:
            raise AuthFailure(ErrorCode.ABSOLUTE_EXPIRATION)
        if int(str(claims.get("exp", 0))) <= now:
            raise AuthFailure(ErrorCode.INACTIVITY)
        user = self.repository.get_user(str(claims["sub"]))
        if user is None or not user.activo or user.credential_version != family.credential_version:
            raise AuthFailure(ErrorCode.REVOKED)
        token_expiration_ms = int(str(claims.get("exp", 0))) * 1000
        if int(str(claims.get("expiraEn", 0))) != token_expiration_ms:
            raise AuthFailure(ErrorCode.ABSOLUTE_EXPIRATION)
        if token_expiration_ms > family.absolute_expiration * 1000:
            raise AuthFailure(ErrorCode.ABSOLUTE_EXPIRATION)
        return user, claims

    def refresh(self, value: str) -> RefreshedSession:
        claims = self.tokens.decode_allow_expired(value, "refresh")
        family_id = str(claims["fam"])
        family = self.repository.get_family(family_id)
        now = int(time.time())
        if family is None or family.revoked or family.user_id != str(claims.get("sub", "")):
            raise AuthFailure(ErrorCode.REVOKED)
        if now >= family.absolute_expiration:
            self.repository.revoke_family(family_id)
            raise AuthFailure(ErrorCode.ABSOLUTE_EXPIRATION)
        if int(str(claims.get("exp", 0))) <= now:
            raise AuthFailure(ErrorCode.INACTIVITY)
        user = self.repository.get_user(family.user_id)
        if user is None or not user.activo or user.credential_version != family.credential_version:
            self.repository.revoke_family(family_id)
            raise AuthFailure(ErrorCode.REVOKED)
        if int(str(claims.get("cv", -1))) != family.credential_version:
            self.repository.revoke_family(family_id)
            raise AuthFailure(ErrorCode.REVOKED)
        if int(str(claims.get("expiraEn", 0))) != int(str(claims.get("exp", 0))) * 1000:
            raise AuthFailure(ErrorCode.REVOKED)
        access = self.tokens.issue_access(user.id_usuario, family_id, family.absolute_expiration)
        refresh = self.tokens.issue_refresh(
            user.id_usuario,
            family_id,
            user.credential_version,
            family.absolute_expiration,
            self.settings.jwt_refresh_inactivity_seconds,
        )
        result = self.repository.rotate_family(
            family_id,
            self.tokens.hash_refresh(value),
            self.tokens.hash_refresh(refresh.value),
            now,
            self.settings.jwt_refresh_grace_seconds,
        )
        if result == "replay":
            raise AuthFailure(ErrorCode.REVOKED)
        if result == "unknown":
            raise AuthFailure(ErrorCode.REVOKED)
        # Re-check inactivity from the stored issuance time, independently of JWT exp.
        return RefreshedSession(user, access, refresh)

    def logout(self, access_value: str | None) -> None:
        if access_value:
            try:
                claims = self.tokens.decode_allow_expired(access_value, "access")
                family_id = claims.get("fam")
                if isinstance(family_id, str):
                    self.repository.revoke_family(family_id)
            except AuthFailure:
                try:
                    claims = self.tokens.decode_spring_access(access_value)
                    token_id = claims.get("jti")
                    expiration = claims.get("exp")
                    if isinstance(token_id, str) and isinstance(expiration, int):
                        self.token_deny_list.revoke(token_id, expiration)
                except (AuthFailure, KeyError, TypeError, ValueError):
                    return

    def _authenticate_spring_access(self, value: str) -> tuple[Usuario, dict[str, object]]:
        claims = self.tokens.decode_spring_access(value)
        now = int(time.time())
        expiration = claims.get("exp")
        if not isinstance(expiration, int):
            raise AuthFailure(ErrorCode.REVOKED)
        if expiration <= now:
            raise AuthFailure(ErrorCode.INACTIVITY)
        activity_ms = claims.get("actividad")
        if not isinstance(activity_ms, int):
            issued_at = claims.get("iat")
            activity_ms = int(issued_at) * 1000 if isinstance(issued_at, int) else 0
        inactivity_limit = self.settings.jwt_refresh_inactivity_seconds
        if activity_ms <= 0 or now - activity_ms // 1000 > inactivity_limit:
            raise AuthFailure(ErrorCode.INACTIVITY)
        if self.token_deny_list.contains(str(claims["jti"])):
            raise AuthFailure(ErrorCode.REVOKED)
        user = self.repository.get_user(str(claims["sub"]))
        if user is None or not user.activo:
            raise AuthFailure(ErrorCode.REVOKED)
        return user, claims


def cleanup_expired_sessions() -> int:
    return get_session_repository().cleanup(int(time.time()))
