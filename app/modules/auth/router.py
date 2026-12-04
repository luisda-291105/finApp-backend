"""HTTP routes and dependency construction for authentication."""

from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status

from app.modules.auth.rate_limit import (
    LoginRateLimiter,
    RateLimitStore,
    RegistrationRateLimiter,
    get_client_ip,
    get_rate_limit_store,
    get_registration_rate_limiter,
)
from app.modules.auth.schemas import (
    LoginRequest,
    ResponseModal,
    UserSummary,
)
from app.modules.auth.service import AuthService
from app.modules.auth.sessions import SessionRepository, SessionService, get_session_repository
from app.modules.auth.tokens import TokenService
from app.modules.usuarios.api import (
    ActualizacionUsuario,
    PasswordVerifier,
    RegistroUsuario,
    Usuario,
    UsuarioCreado,
    UsuarioNoEncontrado,
    UsuariosAPI,
    get_usuarios_api,
)
from app.shared.config import Settings, get_settings

router = APIRouter(prefix="/usuario", tags=["auth"])


@lru_cache
def get_password_verifier() -> PasswordVerifier:
    return PasswordVerifier()


def get_auth_service(
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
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
            identificacion=user.identificacion,
            nombre=user.nombre,
            fechaCreacion=user.fecha_creacion,
            correo=user.correo,
            telefono=user.telefono,
        ),
    )


@router.post("", response_model=UsuarioCreado, status_code=201)
def register_user(
    registration: RegistroUsuario,
    request: Request,
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
    rate_limiter: RegistrationRateLimiter = Depends(get_registration_rate_limiter),  # noqa: B008
) -> UsuarioCreado:
    rate_limiter.check(get_client_ip(request, settings))
    user = users.registrar(
        registration.identificacion,
        registration.nombre,
        registration.correo,
        registration.telefono,
        registration.contrasena,
    )
    return UsuarioCreado(
        idUsuario=user.id_usuario,
        identificacion=user.identificacion,
        nombre=user.nombre,
        fechaCreacion=user.fecha_creacion,
    )


@router.get("/hay-registrados", response_model=ResponseModal)
def registered_users_state(
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
) -> ResponseModal:
    return ResponseModal(
        tipo="exito",
        mensaje="Estado del registro consultado.",
        datos={"hayUsuarios": users.hay_usuarios_registrados()},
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
            identificacion=user.identificacion,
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
            identificacion=user.identificacion,
            nombre=user.nombre,
            fechaCreacion=user.fecha_creacion,
            correo=user.correo,
            telefono=user.telefono,
        ),
    )


def usuario_actual(
    access_cookie: str | None = Cookie(default=None, alias="FINAPP_AUTH"),
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
) -> Usuario:
    from app.modules.auth.errors import AuthFailure, ErrorCode

    if not access_cookie:
        raise AuthFailure(ErrorCode.INACTIVITY)
    user, _ = sessions.authenticate_access(access_cookie)
    return user


def _user_summary(user: Usuario) -> UserSummary:
    return UserSummary(
        idUsuario=user.id_usuario,
        identificacion=user.identificacion,
        nombre=user.nombre,
        fechaCreacion=user.fecha_creacion,
        correo=user.correo,
        telefono=user.telefono,
    )


@router.get("", response_model=list[UserSummary])
def current_user_record(
    user: Usuario = Depends(usuario_actual),  # noqa: B008
) -> list[UserSummary]:
    return [_user_summary(user)]


@router.get("/id/{user_id}", response_model=UserSummary)
def current_user_by_id(
    user_id: str,
    user: Usuario = Depends(usuario_actual),  # noqa: B008
) -> UserSummary:
    if user_id != user.id_usuario:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes acceso a este usuario.",
        )
    return _user_summary(user)


@router.get("/nombre/{name}", response_model=list[UserSummary])
def current_user_by_name(
    name: str,
    user: Usuario = Depends(usuario_actual),  # noqa: B008
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
) -> list[UserSummary]:
    matches = users.buscar_por_nombre(name)
    if not any(match.id_usuario == user.id_usuario for match in matches):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes acceso a este usuario.",
        )
    return [_user_summary(match) for match in matches]


@router.put("/{user_id}", response_model=ResponseModal)
def update_current_user(
    user_id: str,
    changes: ActualizacionUsuario,
    user: Usuario = Depends(usuario_actual),  # noqa: B008
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
) -> ResponseModal:
    """usuario.put: actualiza el perfil propio sin cambiar UUID ni cookie."""
    if user_id != user.id_usuario:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No tienes acceso a este usuario.",
        )
    try:
        updated = users.actualizar(user_id, changes)
    except UsuarioNoEncontrado as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND) from error
    return ResponseModal(
        tipo="exito",
        mensaje="Perfil actualizado.",
        datos=_user_summary(updated),
    )


@router.delete("/{user_id}", response_model=ResponseModal)
def delete_current_user(
    user_id: str,
    response: Response,
    access_cookie: str | None = Cookie(default=None, alias="FINAPP_AUTH"),
    user: Usuario = Depends(usuario_actual),  # noqa: B008
    users: UsuariosAPI = Depends(get_usuarios_api),  # noqa: B008
    sessions: SessionService = Depends(get_session_service),  # noqa: B008
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> ResponseModal:
    """usuario.delete: elimina la cuenta propia y limpia las cookies de sesión."""
    if user_id != user.id_usuario:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes eliminar esta cuenta.",
        )
    if not users.eliminar(user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    sessions.logout(access_cookie)
    _clear_auth_cookies(
        response, settings.jwt_cookie_secure, _same_site(settings.jwt_cookie_same_site)
    )
    return ResponseModal(
        tipo="exito",
        mensaje="Cuenta eliminada.",
        datos={"eliminado": True},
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
