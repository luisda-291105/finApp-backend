"""HTTP routes and dependency construction for authentication."""

from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, Response

from app.modules.auth.passwords import PasswordVerifier
from app.modules.auth.repository import UserRepository, get_user_repository
from app.modules.auth.schemas import LoginRequest, ResponseModal, UserSummary
from app.modules.auth.service import AuthService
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
) -> AuthService:
    return AuthService(users, passwords, TokenService(settings), settings)


@router.post("/login", response_model=ResponseModal)
def login(
    credentials: LoginRequest,
    response: Response,
    auth: AuthService = Depends(get_auth_service),  # noqa: B008
) -> ResponseModal:
    result = auth.login(credentials.identificador, credentials.contrasena)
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


def _same_site(value: str) -> Literal["lax", "strict", "none"]:
    normalized = value.strip().lower()
    if normalized == "strict":
        return "strict"
    if normalized == "none":
        return "none"
    return "lax"
