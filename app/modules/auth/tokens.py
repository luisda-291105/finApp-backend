"""HS256 access token issuance compatible with the FinApp Spring claims."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time
import uuid
from dataclasses import dataclass

import jwt

from app.modules.auth.errors import AuthFailure, ErrorCode
from app.shared.config import Settings


@dataclass(frozen=True)
class AccessToken:
    value: str
    absolute_expiration_ms: int
    max_age_seconds: int


@dataclass(frozen=True)
class SessionToken:
    value: str
    max_age_seconds: int


class TokenService:
    def __init__(self, settings: Settings) -> None:
        secret = settings.jwt_secret
        if not secret:
            raise ValueError(
                "Configura FINAPP_JWT_SECRET con una clave Base64 de al menos 256 bits."
            )
        try:
            key = base64.b64decode(secret.strip(), validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError("FINAPP_JWT_SECRET debe ser Base64 válido.") from error
        if len(key) < 32:
            raise ValueError("FINAPP_JWT_SECRET debe contener al menos 256 bits.")
        if settings.jwt_access_seconds <= 0 or settings.jwt_absolute_seconds <= 0:
            raise ValueError("Las duraciones de sesión deben ser mayores que cero.")
        self._key = key
        self.access_seconds = settings.jwt_access_seconds
        self.absolute_seconds = settings.jwt_absolute_seconds

    def issue_access(
        self,
        user_id: str,
        family_id: str | None = None,
        absolute_expiration: int | None = None,
    ) -> AccessToken:
        if not user_id.strip():
            raise ValueError("El usuario no es válido.")
        issued_at = int(time.time())
        absolute_expiration = absolute_expiration or issued_at + self.absolute_seconds
        expiration = min(issued_at + self.access_seconds, absolute_expiration)
        family = family_id or str(uuid.uuid4())
        payload = {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "iat": issued_at,
            "exp": expiration,
            "tipo": "access",
            "fam": family,
            "expiraEn": expiration * 1000,
        }
        token = jwt.encode(payload, self._key, algorithm="HS256")
        return AccessToken(
            value=token,
            absolute_expiration_ms=absolute_expiration * 1000,
            max_age_seconds=max(0, expiration - issued_at),
        )

    def issue_refresh(
        self,
        user_id: str,
        family_id: str,
        credential_version: int,
        absolute_expiration: int,
        inactivity_seconds: int,
    ) -> SessionToken:
        now = int(time.time())
        expiration = min(now + inactivity_seconds, absolute_expiration)
        payload = {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": expiration,
            "tipo": "refresh",
            "fam": family_id,
            "cv": credential_version,
            "expiraEn": expiration * 1000,
        }
        value = jwt.encode(payload, self._key, algorithm="HS256")
        return SessionToken(value, max(0, expiration - now))

    def decode_allow_expired(self, value: str, expected_type: str) -> dict[str, object]:
        try:
            claims = jwt.decode(
                value, self._key, algorithms=["HS256"], options={"verify_exp": False}
            )
        except jwt.PyJWTError as error:
            raise AuthFailure(ErrorCode.REVOKED) from error
        if (
            claims.get("tipo") != expected_type
            or not isinstance(claims.get("fam"), str)
            or not isinstance(claims.get("sub"), str)
        ):
            raise AuthFailure(ErrorCode.REVOKED)
        return claims

    def decode_spring_access(self, value: str) -> dict[str, object]:
        """Read the stateless HS256 access-token shape issued by the Spring backend."""
        try:
            claims = jwt.decode(
                value, self._key, algorithms=["HS256"], options={"verify_exp": False}
            )
        except jwt.PyJWTError as error:
            raise AuthFailure(ErrorCode.REVOKED) from error
        if (
            not isinstance(claims.get("sub"), str)
            or not claims["sub"].strip()
            or not isinstance(claims.get("jti"), str)
            or not claims["jti"].strip()
            or not isinstance(claims.get("exp"), int)
            or not isinstance(claims.get("expiraEn"), int)
            or "fam" in claims
            or "tipo" in claims
        ):
            raise AuthFailure(ErrorCode.REVOKED)
        expiration_ms = int(claims["exp"]) * 1000
        if abs(int(claims["expiraEn"]) - expiration_ms) >= 1000:
            raise AuthFailure(ErrorCode.REVOKED)
        return claims

    @staticmethod
    def hash_refresh(value: str) -> str:
        return base64.b64encode(hashlib.sha256(value.encode("utf-8")).digest()).decode("ascii")

    @staticmethod
    def constant_hash_match(left: str, right: str) -> bool:
        return hmac.compare_digest(left, right)
