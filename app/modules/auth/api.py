"""Public interface for other modules that need authentication services.

Keep cross-module imports here; implementation modules remain private to auth.
"""

from fastapi import Cookie, Depends

from app.modules.auth.errors import AuthFailure, ErrorCode, register_exception_handlers
from app.modules.auth.repository import AuthUser
from app.modules.auth.router import get_session_service, router
from app.modules.auth.sessions import SessionService


def usuario_actual(
    access_cookie: str | None = Cookie(default=None, alias="FINAPP_AUTH"),
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
) -> AuthUser:
    """Resolve and validate the current user from an access cookie."""
    if not access_cookie:
        raise AuthFailure(ErrorCode.INACTIVITY)
    user, _ = sessions.authenticate_access(access_cookie)
    return user


__all__ = ["register_exception_handlers", "router", "usuario_actual"]
