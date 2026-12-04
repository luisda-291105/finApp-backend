"""Use cases for the usuario table."""

from pydantic import ValidationError

from app.modules.usuarios.errors import IdentificadorDuplicado, UsuarioRegistroInvalido
from app.modules.usuarios.passwords import PasswordVerifier
from app.modules.usuarios.repository import UsuarioRepository
from app.modules.usuarios.schemas import RegistroUsuario, Usuario


class UsuariosService:
    def __init__(
        self, repository: UsuarioRepository, passwords: PasswordVerifier | None = None
    ) -> None:
        self._repository = repository
        self._passwords = passwords or PasswordVerifier()

    def buscar_por_identificador(self, valor: str) -> list[Usuario]:
        return self._repository.buscar_por_identificador(valor)

    def buscar_por_id(self, user_id: str) -> Usuario | None:
        return self._repository.buscar_por_id(user_id)

    def buscar_por_nombre(self, nombre: str) -> list[Usuario]:
        return self._repository.buscar_por_nombre(nombre)

    def actualizar_hash(
        self, user_id: str, new_hash: str, old_hash: str | None = None
    ) -> bool:
        return self._repository.actualizar_hash(user_id, new_hash, old_hash)

    def registrar(
        self,
        identificacion: str,
        nombre: str,
        correo: str | None,
        telefono: str | None,
        contrasena: str,
    ) -> Usuario:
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

    def hay_usuarios_registrados(self) -> bool:
        return self._repository.hay_usuarios_registrados()

    def contar_hashes_legacy(self) -> int:
        return self._repository.contar_hashes_legacy()



__all__ = ["IdentificadorDuplicado", "UsuarioRegistroInvalido", "UsuariosService"]
