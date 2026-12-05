"""Typed environment settings for the FastAPI service."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    app_env: str = Field(default="local", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    request_id_header: str = Field(default="X-Request-ID", alias="REQUEST_ID_HEADER")
    api_port: int = Field(default=8000, alias="API_PORT", ge=1, le=65535)
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    password_hash_write: Literal["pbkdf2", "argon2id"] = Field(
        default="pbkdf2", alias="PASSWORD_HASH_WRITE"
    )
    password_hash_max_concurrency: int = Field(
        default=2, alias="PASSWORD_HASH_MAX_CONCURRENCY", ge=1, le=8
    )
    trusted_proxy_cidrs: str = Field(
        default="127.0.0.1/32,::1/128", alias="FINAPP_PROXIES_CONFIABLES"
    )
    jwt_secret: str | None = Field(default=None, alias="FINAPP_JWT_SECRET")
    jwt_access_seconds: int = Field(default=900, alias="FINAPP_SESION_ACCESS_SECONDS", gt=0)
    jwt_absolute_seconds: int = Field(default=28_800, alias="FINAPP_SESION_ABSOLUTE_SECONDS", gt=0)
    jwt_refresh_inactivity_seconds: int = Field(
        default=1_800, alias="FINAPP_SESION_REFRESH_INACTIVITY_SECONDS", gt=0
    )
    jwt_refresh_grace_seconds: int = Field(
        default=15, alias="FINAPP_SESION_REUSE_GRACE_SECONDS", ge=0
    )
    jwt_cleanup_seconds: int = Field(
        default=3600, alias="FINAPP_SESION_LIMPIEZA_INTERVALO_SECONDS", gt=0
    )
    jwt_cookie_secure: bool = Field(default=True, alias="FINAPP_JWT_COOKIE_SECURE")
    jwt_cookie_same_site: str = Field(default="Lax", alias="FINAPP_JWT_COOKIE_SAME_SITE")


@lru_cache
def get_settings() -> Settings:
    return Settings()
