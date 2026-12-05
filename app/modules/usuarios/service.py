"""Use cases for the usuario table."""

from typing import NoReturn

from pydantic import ValidationError

from app.modules.usuarios.errors import (
    IdentificadorDuplicado,
    UsuarioNoEncontrado,
    UsuarioRegistroInvalido,
)
from app.modules.usuarios.passwords import PasswordVerifier
from app.modules.usuarios.repository import UsuarioRepository
from app.modules.usuarios.schemas import ActualizacionUsuario, RegistroUsuario, Usuario


class UsuariosService:
    """usuarios.service: coordina validación, hashes y persistencia de perfiles."""

    def __init__(
        self, repository: UsuarioRepository, passwords: PasswordVerifier | None = None
    ) -> None:
        self._repository = repository
        self._passwords = passwords or PasswordVerifier()

    def buscar_por_identificador(self, valor: str) -> list[Usuario]:
        """usuarios.buscar_por_identificador: busca por cualquiera de las claves de login."""
        return self._repository.buscar_por_identificador(valor)

    def buscar_por_id(self, user_id: str) -> Usuario | None:
        """usuarios.buscar_por_id: consulta el perfil por su UUID."""
        return self._repository.buscar_por_id(user_id)

    def buscar_por_nombre(self, nombre: str) -> list[Usuario]:
        """usuarios.buscar_por_nombre: consulta perfiles por nombre."""
        return self._repository.buscar_por_nombre(nombre)

    def actualizar_hash(
        self, user_id: str, new_hash: str, old_hash: str | None = None
    ) -> bool:
        """usuarios.actualizar_hash: delega la escritura optimista del hash."""
        return self._repository.actualizar_hash(user_id, new_hash, old_hash)

    def registrar(
        self,
        identificacion: str,
        nombre: str,
        correo: str | None,
        telefono: str | None,
        contrasena: str,
    ) -> Usuario:
        """usuarios.registrar: valida y crea una cuenta nueva."""
        try:
            registration = RegistroUsuario(
                identificacion=identificacion,
                nombre=nombre,
                correo=correo,
                telefono=telefono,
                contrasena=contrasena,
            )
        except ValidationError as error:
            field_names = {
                "idUsuario": "identificacion",
                "identificacion": "identificacion",
                "nombre": "nombre",
                "correo": "correo",
                "telefono": "telefono",
                "contrasena": "contrasena",
            }
            fields = sorted(
                {
                    field_names[str(item["loc"][-1])]
                    for item in error.errors()
                    if item.get("loc") and str(item["loc"][-1]) in field_names
                }
            )
            raise UsuarioRegistroInvalido(
                400,
                "Corrige los campos indicados.",
                fields[0] if len(fields) == 1 else None,
                code="VALIDATION_ERROR",
                fields=fields,
            ) from error

        try:
            return self._repository.crear(
                registration.identificacion,
                registration.nombre,
                str(registration.correo) if registration.correo else None,
                registration.telefono,
                self._passwords.hash_password(registration.contrasena),
            )
        except IdentificadorDuplicado as error:
            public_fields = {
                "identificacion": ("identificacion", "IDENTIFICATION_TAKEN"),
                "nombre": ("nombre", "NAME_TAKEN"),
                "correo": ("correo", "EMAIL_TAKEN"),
                "telefono": ("telefono", "PHONE_TAKEN"),
            }
            field, code = public_fields[error.campo]
            messages = {
                "identificacion": "Ya existe un usuario con esta identificación.",
                "nombre": "Ya existe un usuario con este nombre.",
                "correo": "Ya existe una cuenta con este correo.",
                "telefono": "Ya existe una cuenta con este teléfono.",
            }
            raise UsuarioRegistroInvalido(
                409, messages[field], field, code=code
            ) from error

    def actualizar(self, user_id: str, changes: ActualizacionUsuario) -> Usuario:
        """usuarios.actualizar: valida cambios de perfil y conserva el UUID."""
        if changes.idUsuario is not None and changes.idUsuario != user_id:
            raise UsuarioRegistroInvalido(
                422,
                "El identificador interno no se puede modificar.",
                "idUsuario",
                code="USER_ID_IMMUTABLE",
                fields=["idUsuario"],
            )
        password_hash = (
            self._passwords.hash_password(changes.contrasena)
            if changes.contrasena is not None
            else None
        )
        try:
            user = self._repository.actualizar(
                user_id,
                changes.identificacion,
                changes.nombre,
                str(changes.correo) if changes.correo else None,
                changes.telefono,
                password_hash,
            )
        except IdentificadorDuplicado as error:
            self._raise_duplicate(error)
        if user is None:
            raise UsuarioNoEncontrado(user_id)
        return user

    @staticmethod
    def _raise_duplicate(error: IdentificadorDuplicado) -> NoReturn:
        """usuarios.error_duplicate: traduce el índice conflictivo a error público."""
        public_fields = {
            "identificacion": ("identificacion", "IDENTIFICATION_TAKEN"),
            "nombre": ("nombre", "NAME_TAKEN"),
            "correo": ("correo", "EMAIL_TAKEN"),
            "telefono": ("telefono", "PHONE_TAKEN"),
        }
        field, code = public_fields[error.campo]
        messages = {
            "identificacion": "Ya existe un usuario con esta identificación.",
            "nombre": "Ya existe un usuario con este nombre.",
            "correo": "Ya existe una cuenta con este correo.",
            "telefono": "Ya existe una cuenta con este teléfono.",
        }
        raise UsuarioRegistroInvalido(409, messages[field], field, code=code) from error

    def eliminar(self, user_id: str) -> bool:
        """usuarios.eliminar: elimina la cuenta con su credencial y sesión."""
        return self._repository.eliminar(user_id)

    def hay_usuarios_registrados(self) -> bool:
        """usuarios.hay_usuarios_registrados: informa si hay cuentas creadas."""
        return self._repository.hay_usuarios_registrados()

    def contar_hashes_legacy(self) -> int:
        """usuarios.contar_hashes_legacy: consulta el total de hashes heredados."""
        return self._repository.contar_hashes_legacy()

    def contar_hashes_por_formato(self) -> dict[str, int]:
        """usuarios.contar_hashes_por_formato: devuelve solo conteos agregados."""
        return self._repository.contar_hashes_por_formato()



__all__ = ["IdentificadorDuplicado", "UsuarioRegistroInvalido", "UsuariosService"]
