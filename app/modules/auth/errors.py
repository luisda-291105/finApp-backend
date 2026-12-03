"""One catalog for public authentication errors and internal reasons."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, Literal, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.shared.config import get_settings
from app.shared.logging import request_id_context

logger = logging.getLogger("finapp.auth.errors")


class ErrorCode(StrEnum):
    """Stable public codes and private causes, with public mapping in each member."""

    AUTH_INVALID_CREDENTIALS = ("AUTH_INVALID_CREDENTIALS", 401, "Credenciales incorrectas", None)
    INVALID_PASSWORD = (
        "INVALID_PASSWORD",
        401,
        "Credenciales incorrectas",
        "AUTH_INVALID_CREDENTIALS",
    )
    USER_NOT_FOUND = ("USER_NOT_FOUND", 401, "Credenciales incorrectas", "AUTH_INVALID_CREDENTIALS")
    USER_INACTIVE = ("USER_INACTIVE", 401, "Credenciales incorrectas", "AUTH_INVALID_CREDENTIALS")
    AMBIGUOUS_USER = ("AMBIGUOUS_USER", 401, "Credenciales incorrectas", "AUTH_INVALID_CREDENTIALS")

    VALIDATION_ERROR = ("VALIDATION_ERROR", 400, "Completa los campos", None)
    IDENTIFIER_REQUIRED = ("IDENTIFIER_REQUIRED", 400, "Completa los campos", "VALIDATION_ERROR")
    PASSWORD_REQUIRED = ("PASSWORD_REQUIRED", 400, "Completa los campos", "VALIDATION_ERROR")
    IDENTIFIER_TOO_LONG = ("IDENTIFIER_TOO_LONG", 400, "Completa los campos", "VALIDATION_ERROR")
    PASSWORD_TOO_LONG = ("PASSWORD_TOO_LONG", 400, "Completa los campos", "VALIDATION_ERROR")

    AUTH_RATE_LIMITED = ("AUTH_RATE_LIMITED", 429, "Intenta más tarde", None)
    LOCK_IDENTIFIER_IP = ("LOCK_IDENTIFIER_IP", 429, "Intenta más tarde", "AUTH_RATE_LIMITED")
    LOCK_ACCOUNT = ("LOCK_ACCOUNT", 429, "Intenta más tarde", "AUTH_RATE_LIMITED")
    LOCK_IP = ("LOCK_IP", 429, "Intenta más tarde", "AUTH_RATE_LIMITED")

    AUTH_SESSION_EXPIRED = ("AUTH_SESSION_EXPIRED", 401, "Tu sesión ha expirado", None)
    INACTIVITY = ("INACTIVITY", 401, "Tu sesión ha expirado", "AUTH_SESSION_EXPIRED")
    ABSOLUTE_EXPIRATION = (
        "ABSOLUTE_EXPIRATION",
        401,
        "Tu sesión ha expirado",
        "AUTH_SESSION_EXPIRED",
    )
    REVOKED = ("REVOKED", 401, "Tu sesión ha expirado", "AUTH_SESSION_EXPIRED")

    INTERNAL_ERROR = ("INTERNAL_ERROR", 500, "Ocurrió un error inesperado", None)
    UNHANDLED_EXCEPTION = (
        "UNHANDLED_EXCEPTION",
        500,
        "Ocurrió un error inesperado",
        "INTERNAL_ERROR",
    )

    http_status: int
    public_message: str
    public_code: str

    def __new__(
        cls,
        value: str,
        http_status: int,
        public_message: str,
        public_code: str | None,
    ) -> ErrorCode:
        member = str.__new__(cls, value)
        member._value_ = value
        member.http_status = http_status
        member.public_message = public_message
        member.public_code = public_code or value
        return member

    @property
    def is_internal(self) -> bool:
        return self.public_code != self.value

    @property
    def public_definition(self) -> ErrorCode:
        return ErrorCode.__members__[self.public_code]


class AuthFailure(Exception):
    def __init__(
        self, reason: ErrorCode, fields: list[str] | None = None, retry_after: int | None = None
    ) -> None:
        self.reason = reason
        self.fields = fields or []
        self.retry_after = retry_after
        super().__init__(reason.value)


class RegistrationFailure(Exception):
    def __init__(self, status_code: int, message: str, field: str | None = None) -> None:
        self.status_code = status_code
        self.message = message
        self.field = field
        super().__init__(message)


def _error_response(
    reason: ErrorCode,
    request_id: str,
    fields: list[str] | None = None,
    *,
    log_event: bool = True,
    request_id_header: str = "X-Request-ID",
    settings: Any = None,
    clear_refresh_cookie: bool = False,
) -> JSONResponse:
    public = reason.public_definition
    if log_event:
        logger.warning(
            "authentication_request_rejected",
            extra={
                "request_id": request_id,
                "error_code": public.value,
                "reason_code": reason.value,
                "fields": fields or [],
            },
        )
    response = JSONResponse(
        status_code=public.http_status,
        headers={"Cache-Control": "no-store", request_id_header: request_id},
        content={
            "tipo": "error",
            "mensaje": public.public_message,
            "campo": None,
            "datos": {
                "code": public.value,
                "campos": fields or [],
                "request_id": request_id,
            },
        },
    )
    if public.value == ErrorCode.AUTH_SESSION_EXPIRED.value:
        cookie_settings = settings or get_settings()
        secure = (
            cookie_settings.jwt_cookie_secure
            or cookie_settings.jwt_cookie_same_site.strip().lower() == "none"
        )
        same_site = cookie_settings.jwt_cookie_same_site.strip().lower()
        if same_site not in {"lax", "strict", "none"}:
            same_site = "lax"
        response.delete_cookie(
            "FINAPP_AUTH",
            path="/",
            secure=secure,
            httponly=True,
            samesite=cast(Literal["lax", "strict", "none"], same_site),
        )
        # An expired access cookie can still be refreshed; only invalidate refresh on its endpoint.
        if clear_refresh_cookie:
            response.delete_cookie(
                "FINAPP_REFRESH",
                path="/usuario/refresh",
                secure=secure,
                httponly=True,
                samesite="strict",
            )
    return response


def _validation_reason(errors: Sequence[Mapping[str, Any]]) -> ErrorCode:
    for error in errors:
        location = error.get("loc", ())
        field = location[-1] if location else ""
        kind = error.get("type", "")
        if field == "identificador":
            return (
                ErrorCode.IDENTIFIER_TOO_LONG
                if kind == "string_too_long"
                else ErrorCode.IDENTIFIER_REQUIRED
            )
        if field == "contrasena":
            return (
                ErrorCode.PASSWORD_TOO_LONG
                if kind == "string_too_long"
                else ErrorCode.PASSWORD_REQUIRED
            )
    return ErrorCode.VALIDATION_ERROR


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", request_id_context.get())


def _request_id_header(request: Request) -> str:
    return getattr(request.state, "request_id_header", "X-Request-ID")


def register_exception_handlers(application: FastAPI) -> None:
    @application.exception_handler(RegistrationFailure)
    async def registration_failure_handler(
        request: Request, error: RegistrationFailure
    ) -> JSONResponse:
        request_id = _request_id(request)
        logger.info(
            "registration_rejected",
            extra={"request_id": request_id, "status": error.status_code, "field": error.field},
        )
        return JSONResponse(
            status_code=error.status_code,
            headers={
                "Cache-Control": "no-store",
                _request_id_header(request): request_id,
            },
            content={
                "tipo": "error",
                "mensaje": error.message,
                "campo": error.field,
                "datos": None,
            },
        )

    @application.exception_handler(AuthFailure)
    async def auth_failure_handler(request: Request, error: AuthFailure) -> JSONResponse:
        response = _error_response(
            error.reason,
            _request_id(request),
            error.fields,
            request_id_header=_request_id_header(request),
            settings=getattr(request.app.state, "auth_settings", None),
            clear_refresh_cookie=request.url.path == "/usuario/refresh",
        )
        if error.retry_after is not None:
            response.headers["Retry-After"] = str(error.retry_after)
        return response

    @application.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        errors = error.errors()
        fields = sorted({str(item["loc"][-1]) for item in errors if item.get("loc")})
        return _error_response(
            _validation_reason(errors),
            _request_id(request),
            fields,
            request_id_header=_request_id_header(request),
            settings=getattr(request.app.state, "auth_settings", None),
            clear_refresh_cookie=request.url.path == "/usuario/refresh",
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, error: Exception) -> JSONResponse:
        request_id = _request_id(request)
        logger.exception(
            "unhandled_application_exception",
            extra={
                "request_id": request_id,
                "error_code": ErrorCode.INTERNAL_ERROR.value,
                "reason_code": ErrorCode.UNHANDLED_EXCEPTION.value,
            },
        )
        return _error_response(
            ErrorCode.UNHANDLED_EXCEPTION,
            request_id,
            log_event=False,
            request_id_header=_request_id_header(request),
            settings=getattr(request.app.state, "auth_settings", None),
            clear_refresh_cookie=request.url.path == "/usuario/refresh",
        )
