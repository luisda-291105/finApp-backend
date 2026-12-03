"""Request and response models for the public authentication contract."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identificador: str = Field(min_length=1, max_length=255)
    contrasena: str = Field(min_length=1, max_length=128)

    @field_validator("identificador")
    @classmethod
    def strip_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("identifier is required")
        return cleaned

    @field_validator("contrasena")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("password is required")
        return value


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idUsuario: str = Field(min_length=1, max_length=36)
    nombre: str = Field(min_length=1, max_length=100)
    correo: str | None = Field(default=None, max_length=255)
    telefono: str | None = Field(default=None, max_length=30)
    contrasena: str = Field(min_length=8, max_length=128)
    fechaCreacion: date | None = None

    @field_validator("idUsuario", "nombre")
    @classmethod
    def strip_required_values(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("required value")
        return value

    @field_validator("correo", "telefono", mode="before")
    @classmethod
    def normalize_optional_contact(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("contrasena")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("password is required")
        return value


class UserSummary(BaseModel):
    idUsuario: str
    nombre: str
    fechaCreacion: date
    correo: str | None
    telefono: str | None


class UserCreated(BaseModel):
    idUsuario: str
    nombre: str
    fechaCreacion: date


class ResponseModal(BaseModel):
    tipo: Literal["exito", "error", "aviso"]
    mensaje: str
    campo: str | None = None
    datos: UserSummary | dict[str, object] | None = None
