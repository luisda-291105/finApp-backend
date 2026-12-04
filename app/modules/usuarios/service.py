"""Use cases for the usuario table."""

import re

from app.modules.usuarios.errors import IdentificadorDuplicado, UsuarioRegistroInvalido
from app.modules.usuarios.passwords import PasswordVerifier
from app.modules.usuarios.repository import UsuarioRepository
from app.modules.usuarios.schemas import Usuario

_VALID_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_VALID_PHONE = re.compile(r"^\+?\d{7,15}$")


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
        normalized_id = identificacion.strip()
        normalized_name = nombre.strip()
        if not normalized_id:
            raise UsuarioRegistroInvalido(
                400, "La identificación es obligatoria.", "identificacion"
            )
        if len(normalized_id) > 50:
            raise UsuarioRegistroInvalido(
                400, "La identificación no puede superar 50 caracteres.", "identificacion"
            )
        if not normalized_name:
            raise UsuarioRegistroInvalido(400, "El nombre es obligatorio.", "nombre")
        if len(normalized_name) > 100:
            raise UsuarioRegistroInvalido(
                400, "El nombre no puede superar 100 caracteres.", "nombre"
            )
        if not contrasena.strip() or len(contrasena) < 8:
            raise UsuarioRegistroInvalido(
                400, "La contraseña debe tener al menos 8 caracteres.", "contrasena"
            )
        if len(contrasena) > 128:
            raise UsuarioRegistroInvalido(
                400, "La contraseña no puede superar 128 caracteres.", "contrasena"
            )
        normalized_email = correo.strip().lower() if correo and correo.strip() else None
        if normalized_email and (
            len(normalized_email) > 255 or not _VALID_EMAIL.fullmatch(normalized_email)
        ):
            raise UsuarioRegistroInvalido(
                400, "Ingresa un correo electrónico válido.", "correo"
            )
        normalized_phone = self._normalize_phone(telefono)
        if normalized_phone and not _VALID_PHONE.fullmatch(normalized_phone):
            raise UsuarioRegistroInvalido(
                400, "Ingresa un teléfono válido con al menos 7 dígitos.", "telefono"
            )
        try:
            return self._repository.crear(
                normalized_id,
                normalized_name,
                normalized_email,
                normalized_phone,
                self._passwords.hash_password(contrasena),
            )
        except IdentificadorDuplicado as error:
            field = "idUsuario" if error.campo == "identificacion" else error.campo
            messages = {
                "idUsuario": "Ya existe un usuario con esta identificación.",
                "correo": "Ya existe una cuenta con este correo.",
                "telefono": "Ya existe una cuenta con este teléfono.",
            }
            raise UsuarioRegistroInvalido(409, messages[field], field) from error

    def hay_usuarios_registrados(self) -> bool:
        return self._repository.hay_usuarios_registrados()

    def contar_hashes_legacy(self) -> int:
        return self._repository.contar_hashes_legacy()

    @staticmethod
    def _normalize_phone(phone: str | None) -> str | None:
        if not phone or not phone.strip():
            return None
        value = phone.strip()
        if re.fullmatch(r"^[+\d\s().-]+$", value):
            return re.sub(r"[\s().-]", "", value)
        return value


__all__ = ["IdentificadorDuplicado", "UsuarioRegistroInvalido", "UsuariosService"]
