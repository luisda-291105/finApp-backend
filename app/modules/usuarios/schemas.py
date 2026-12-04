"""User-domain records and API schemas."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator

_IDENTIFICATION_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,50}$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")
_PHONE_INPUT_PATTERN = re.compile(r"^[+\d\s().-]+$")
_RESERVED_IDENTIFICATIONS = {
    "admin",
    "administrator",
    "root",
    "support",
    "system",
}


@dataclass
class Usuario:
    id_usuario: str
    identificacion: str | None
    nombre: str
    correo: str | None
    telefono: str | None
    password_hash: str
    fecha_creacion: date
    activo: bool = True
    credential_version: int = 0


class RegistroUsuario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identificacion: str = Field(
        min_length=3,
        max_length=50,
        validation_alias=AliasChoices("identificacion", "idUsuario"),
    )
    nombre: str = Field(min_length=3, max_length=50)
    correo: EmailStr | None = Field(default=None, max_length=254)
    telefono: str | None = Field(default=None, max_length=30)
    contrasena: str = Field(min_length=8, max_length=128)

    @field_validator("identificacion", mode="before")
    @classmethod
    def normalize_identification(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        normalized = unicodedata.normalize("NFKC", value).strip().upper()
        if not _IDENTIFICATION_PATTERN.fullmatch(normalized):
            raise ValueError("Usa de 3 a 50 letras, números, puntos, guiones o guiones bajos.")
        try:
            uuid.UUID(normalized)
        except ValueError:
            pass
        else:
            raise ValueError("La identificación no puede tener formato UUID.")
        if normalized.casefold() in _RESERVED_IDENTIFICATIONS:
            raise ValueError("La identificación está reservada.")
        return normalized

    @field_validator("nombre", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        normalized = " ".join(unicodedata.normalize("NFKC", value).split())
        if "@" in normalized:
            raise ValueError("El nombre no puede tener formato de correo.")
        phone = re.sub(r"[\s().-]", "", normalized)
        if _PHONE_PATTERN.fullmatch(phone):
            raise ValueError("El nombre no puede tener formato de teléfono.")
        return normalized

    @field_validator("correo", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value.lower() if value else None
        return value

    @field_validator("telefono", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            return None
        if not _PHONE_INPUT_PATTERN.fullmatch(value):
            raise ValueError("El teléfono solo admite números y el signo +.")
        normalized = re.sub(r"[\s().-]", "", value)
        if not _PHONE_PATTERN.fullmatch(normalized):
            raise ValueError("El teléfono debe tener entre 7 y 15 dígitos.")
        return normalized

    @field_validator("contrasena")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("La contraseña no puede contener solo espacios.")
        return value


class ActualizacionUsuario(BaseModel):
    """Payload editable de perfil, con el UUID solo para detectar intentos de cambio."""

    model_config = ConfigDict(extra="forbid")

    idUsuario: str | None = None
    identificacion: str = Field(min_length=3, max_length=50)
    nombre: str = Field(min_length=3, max_length=50)
    correo: EmailStr | None = Field(default=None, max_length=254)
    telefono: str | None = Field(default=None, max_length=30)
    contrasena: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("identificacion", mode="before")
    @classmethod
    def normalize_identification(cls, value: object) -> object:
        """Aplica al perfil las mismas reglas del identificador de registro."""
        return RegistroUsuario.normalize_identification(value)

    @field_validator("nombre", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        """Normaliza y valida el nombre editable."""
        return RegistroUsuario.normalize_name(value)

    @field_validator("correo", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        """Convierte los correos vacíos a NULL y normaliza su caja."""
        return RegistroUsuario.normalize_email(value)

    @field_validator("telefono", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> object:
        """Normaliza el teléfono o convierte un campo vacío a NULL."""
        return RegistroUsuario.normalize_phone(value)

    @field_validator("contrasena", mode="before")
    @classmethod
    def normalize_password(cls, value: object) -> object:
        """Interpreta una contraseña vacía como conservar la actual."""
        if isinstance(value, str) and not value.strip():
            return None
        return value


class UsuarioCreado(BaseModel):
    idUsuario: str
    identificacion: str | None = None
    nombre: str
    fechaCreacion: date
