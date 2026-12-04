"""User-domain records and API schemas."""

from dataclasses import dataclass
from datetime import date

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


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

    identificacion: str = Field(validation_alias=AliasChoices("identificacion", "idUsuario"))
    nombre: str
    correo: str | None = None
    telefono: str | None = None
    contrasena: str


class UsuarioCreado(BaseModel):
    idUsuario: str
    nombre: str
    fechaCreacion: date
