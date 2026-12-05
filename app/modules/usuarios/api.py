"""Public API for modules that need user records or credential updates."""

from typing import Protocol

from app.modules.usuarios.errors import (
    IdentificadorDuplicado,
    UsuarioNoEncontrado,
    UsuarioRegistroInvalido,
)
from app.modules.usuarios.passwords import PasswordVerifier
from app.modules.usuarios.repository import get_usuario_repository
from app.modules.usuarios.schemas import (
    ActualizacionUsuario,
    RegistroUsuario,
    Usuario,
    UsuarioCreado,
)
from app.modules.usuarios.service import UsuariosService


class UsuariosAPI(Protocol):
    """usuarios.api: define el contrato público de perfiles."""

    def buscar_por_identificador(self, valor: str) -> list[Usuario]: ...

    def buscar_por_id(self, user_id: str) -> Usuario | None: ...

    def buscar_por_nombre(self, nombre: str) -> list[Usuario]: ...

    def actualizar(self, user_id: str, cambios: ActualizacionUsuario) -> Usuario:
        """usuarios.api.actualizar: actualiza el perfil propio."""
        ...

    def eliminar(self, user_id: str) -> bool:
        """usuarios.api.eliminar: elimina el perfil propio."""
        ...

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

    def contar_hashes_por_formato(self) -> dict[str, int]: ...


def get_usuarios_api() -> UsuariosAPI:
    """usuarios.dependency: construye el servicio de perfiles."""
    return UsuariosService(get_usuario_repository())


__all__ = [
    "IdentificadorDuplicado",
    "ActualizacionUsuario",
    "PasswordVerifier",
    "RegistroUsuario",
    "Usuario",
    "UsuarioCreado",
    "UsuarioRegistroInvalido",
    "UsuariosAPI",
    "UsuarioNoEncontrado",
    "UsuariosService",
    "get_usuarios_api",
]
