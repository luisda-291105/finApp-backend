"""HS256 access token issuance compatible with the FinApp Spring claims."""

from __future__ import annotations

import base64
import binascii
import time
import uuid
from dataclasses import dataclass

import jwt

from app.shared.config import Settings


@dataclass(frozen=True)
class AccessToken:
    value: str
    family_id: str
    absolute_expiration_ms: int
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

    def issue_access(self, user_id: str, family_id: str | None = None) -> AccessToken:
        if not user_id.strip():
            raise ValueError("El usuario no es válido.")
        issued_at = int(time.time())
        absolute_expiration = issued_at + self.absolute_seconds
        expiration = min(issued_at + self.access_seconds, absolute_expiration)
        family = family_id or str(uuid.uuid4())
        payload = {
            "sub": user_id,
            "jti": str(uuid.uuid4()),
            "iat": issued_at,
            "exp": expiration,
            "tipo": "access",
            "fam": family,
            "expiraEn": absolute_expiration * 1000,
        }
        token = jwt.encode(payload, self._key, algorithm="HS256")
        return AccessToken(
            value=token,
            family_id=family,
            absolute_expiration_ms=absolute_expiration * 1000,
            max_age_seconds=max(0, expiration - issued_at),
        )
