"""HTTP routes and dependency construction for authentication."""

from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, Request, Response

from app.modules.auth.passwords import PasswordVerifier
from app.modules.auth.rate_limit import (
    LoginRateLimiter,
    RateLimitStore,
    get_client_ip,
    get_rate_limit_store,
)
from app.modules.auth.repository import UserRepository, get_user_repository
from app.modules.auth.schemas import (
    LoginRequest,
    RegisterRequest,
    ResponseModal,
    UserCreated,
    UserSummary,
)
from app.modules.auth.service import AuthService
from app.modules.auth.sessions import SessionRepository, SessionService, get_session_repository
from app.modules.auth.tokens import TokenService
from app.shared.config import Settings, get_settings

router = APIRouter(prefix="/usuario", tags=["auth"])


@lru_cache
def get_password_verifier() -> PasswordVerifier:
    return PasswordVerifier()


def get_auth_service(
    users: UserRepository = Depends(get_user_repository),  # noqa: B008
    passwords: PasswordVerifier = Depends(get_password_verifier),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    sessions: SessionRepository = Depends(get_session_repository),  # noqa: B008
    rate_limit_store: RateLimitStore = Depends(get_rate_limit_store),  # noqa: B008
) -> AuthService:
    return AuthService(
        users,
        passwords,
        TokenService(settings),
        settings,
        sessions,
        LoginRateLimiter(rate_limit_store),
    )


def get_session_service(
    sessions: SessionRepository = Depends(get_session_repository),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> SessionService:
    return SessionService(sessions, TokenService(settings), settings)


@router.post("/login", response_model=ResponseModal)
def login(
    credentials: LoginRequest,
    response: Response,
    request: Request,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> ResponseModal:
    if not auth.has_registered_users():
        return ResponseModal(
            tipo="aviso",
            mensaje="Aún no hay cuentas registradas. Crea una cuenta para comenzar.",
            campo="credenciales",
        )
    client_ip = get_client_ip(request, auth.settings)
    result = auth.login(credentials.identificador, credentials.contrasena, client_ip)
    same_site = _same_site(auth.settings.jwt_cookie_same_site)
    response.set_cookie(
        key="FINAPP_AUTH",
        value=result.token.value,
        max_age=result.token.max_age_seconds,
        path="/",
        httponly=True,
        secure=auth.settings.jwt_cookie_secure or same_site == "none",
        samesite=same_site,
    )
    _set_refresh_cookie(
        response,
        result.refresh_token.value,
        result.refresh_token.max_age_seconds,
        auth.settings.jwt_cookie_secure,
        same_site,
    )
    user = result.user
    return ResponseModal(
        tipo="exito",
        mensaje="Sesión iniciada.",
        datos=UserSummary(
            idUsuario=user.id_usuario,
            nombre=user.nombre,
            fechaCreacion=user.fecha_creacion,
            correo=user.correo,
            telefono=user.telefono,
        ),
    )


@router.post("", response_model=UserCreated, status_code=201)
def register_user(
    registration: RegisterRequest,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> UserCreated:
    user = auth.register(
        registration.idUsuario,
        registration.nombre,
        registration.correo,
        registration.telefono,
        registration.contrasena,
    )
    return UserCreated(
        idUsuario=user.id_usuario,
        nombre=user.nombre,
        fechaCreacion=user.fecha_creacion,
    )


@router.get("/hay-registrados", response_model=ResponseModal)
def registered_users_state(
    users: UserRepository = Depends(get_user_repository),  # noqa: B008
) -> ResponseModal:
    return ResponseModal(
        tipo="exito",
        mensaje="Estado del registro consultado.",
        datos={"hayUsuarios": users.has_registered_users()},
    )


@router.post("/refresh", response_model=ResponseModal)
def refresh(
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias="FINAPP_REFRESH"),
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
) -> ResponseModal:
    from app.modules.auth.errors import AuthFailure, ErrorCode

    if not refresh_cookie:
        raise AuthFailure(ErrorCode.INACTIVITY)
    result = sessions.refresh(refresh_cookie)
    same_site = _same_site(sessions.settings.jwt_cookie_same_site)
    response.set_cookie(
        key="FINAPP_AUTH",
        value=result.access.value,
        max_age=result.access.max_age_seconds,
        path="/",
        httponly=True,
        secure=sessions.settings.jwt_cookie_secure or same_site == "none",
        samesite=same_site,
    )
    _set_refresh_cookie(
        response,
        result.refresh.value,
        result.refresh.max_age_seconds,
        sessions.settings.jwt_cookie_secure,
        same_site,
    )
    user = result.user
    return ResponseModal(
        tipo="exito",
        mensaje="Sesión renovada.",
        datos=UserSummary(
            idUsuario=user.id_usuario,
            nombre=user.nombre,
            fechaCreacion=user.fecha_creacion,
            correo=user.correo,
            telefono=user.telefono,
        ),
    )


@router.post("/logout", response_model=ResponseModal)
def logout(
    response: Response,
    access_cookie: str | None = Cookie(default=None, alias="FINAPP_AUTH"),
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
) -> ResponseModal:
    sessions.logout(access_cookie)
    _clear_auth_cookies(
        response,
        sessions.settings.jwt_cookie_secure,
        _same_site(sessions.settings.jwt_cookie_same_site),
    )
    return ResponseModal(tipo="exito", mensaje="Sesión cerrada.")


@router.get("/activo", response_model=ResponseModal)
def active_user(
    access_cookie: str | None = Cookie(default=None, alias="FINAPP_AUTH"),
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
) -> ResponseModal:
    from app.modules.auth.errors import AuthFailure, ErrorCode

    if not access_cookie:
        raise AuthFailure(ErrorCode.INACTIVITY)
    user, _ = sessions.authenticate_access(access_cookie)
    return ResponseModal(
        tipo="exito",
        mensaje="Sesión activa.",
        datos=UserSummary(
            idUsuario=user.id_usuario,
            nombre=user.nombre,
            fechaCreacion=user.fecha_creacion,
            correo=user.correo,
            telefono=user.telefono,
        ),
    )


def _set_refresh_cookie(
    response: Response,
    value: str,
    max_age: int,
    secure: bool,
    same_site: Literal["lax", "strict", "none"],
) -> None:
    response.set_cookie(
        key="FINAPP_REFRESH",
        value=value,
        max_age=max_age,
        path="/usuario/refresh",
        httponly=True,
        secure=secure or same_site == "none",
        samesite="strict",
    )


def _clear_auth_cookies(
    response: Response, secure: bool, same_site: Literal["lax", "strict", "none"]
) -> None:
    response.delete_cookie(
        "FINAPP_AUTH",
        path="/",
        secure=secure or same_site == "none",
        httponly=True,
        samesite=same_site,
    )
    response.delete_cookie(
        "FINAPP_REFRESH",
        path="/usuario/refresh",
        secure=secure or same_site == "none",
        httponly=True,
        samesite="strict",
    )


def _same_site(value: str) -> Literal["lax", "strict", "none"]:
    normalized = value.strip().lower()
    if normalized == "strict":
        return "strict"
    if normalized == "none":
        return "none"
    return "lax"
