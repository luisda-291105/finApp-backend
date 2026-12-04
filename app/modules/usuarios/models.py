"""SQLAlchemy mapping for the usuario table only."""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, Boolean, Date, Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UsuarioModel(Base):
    __tablename__ = "usuario"

    id_usuario: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    identificacion: Mapped[str | None] = mapped_column(String(50), nullable=True)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    correo: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True, unique=True)
    contrasena: Mapped[str] = mapped_column(String(255), nullable=False)
    fecha_creacion: Mapped[Date] = mapped_column(Date, nullable=False)
    google_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    telegram_username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    activo: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=True)
    credential_version: Mapped[int | None] = mapped_column(BigInteger, nullable=True, default=0)

    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_general_ci",
    }


Index("uq_usuario_identificacion", UsuarioModel.identificacion, unique=True)
