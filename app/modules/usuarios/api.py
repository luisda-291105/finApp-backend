"""Public API for modules that need user records or credential updates."""

from typing import Protocol

from app.modules.usuarios.errors import IdentificadorDuplicado, UsuarioRegistroInvalido
from app.modules.usuarios.passwords import PasswordVerifier
from app.modules.usuarios.repository import get_usuario_repository
from app.modules.usuarios.schemas import RegistroUsuario, Usuario, UsuarioCreado
from app.modules.usuarios.service import UsuariosService


class UsuariosAPI(Protocol):
    def buscar_por_identificador(self, valor: str) -> list[Usuario]: ...

    def buscar_por_id(self, user_id: str) -> Usuario | None: ...

    def buscar_por_nombre(self, nombre: str) -> list[Usuario]: ...

    def actualizar_hash(
        self, user_id: str, new_hash: str, old_hash: str | None = None
    ) -> bool: ...

    def registrar(
        self,
        identificacion: str,
        nombre: str,
        correo: str | None,
        telefono: str | None,
        contrasena: str,
    ) -> Usuario: ...

    def hay_usuarios_registrados(self) -> bool: ...

    def contar_hashes_legacy(self) -> int: ...


def get_usuarios_api() -> UsuariosAPI:
    return UsuariosService(get_usuario_repository())


__all__ = [
    "IdentificadorDuplicado",
    "PasswordVerifier",
    "RegistroUsuario",
    "Usuario",
    "UsuarioCreado",
    "UsuarioRegistroInvalido",
    "UsuariosAPI",
    "UsuariosService",
    "get_usuarios_api",
]
