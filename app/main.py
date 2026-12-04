"""Application entry point for the migration service."""

import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from app.modules.auth.api import register_exception_handlers
from app.modules.auth.api import router as auth_router
from app.modules.auth.rate_limit import RegistrationRateLimiter, cleanup_expired_lockouts
from app.modules.auth.service import report_legacy_password_metric
from app.modules.auth.sessions import cleanup_expired_sessions
from app.shared.config import Settings, get_settings
from app.shared.logging import configure_logging, request_id_context

logger = logging.getLogger("finapp.http")
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async def cleanup_loop() -> None:
            while True:
                await asyncio.sleep(config.jwt_cleanup_seconds)
                try:
                    await asyncio.to_thread(cleanup_expired_sessions)
                    await asyncio.to_thread(cleanup_expired_lockouts)
                    await asyncio.to_thread(report_legacy_password_metric)
                except Exception:
                    logger.exception("auth_state_cleanup_failed")

        task = asyncio.create_task(cleanup_loop())
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    application = FastAPI(title="FinApp API", version="0.1.0", lifespan=lifespan)
    application.state.auth_settings = config
    application.state.registration_rate_limiter = RegistrationRateLimiter()
    application.include_router(auth_router)
    register_exception_handlers(application)

    @application.middleware("http")
    async def request_context(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        supplied_id = request.headers.get(config.request_id_header, "")
        request_id = (
            supplied_id if _REQUEST_ID_PATTERN.fullmatch(supplied_id) else str(uuid.uuid4())
        )
        request.state.request_id = request_id
        request.state.request_id_header = config.request_id_header
        token = request_id_context.set(request_id)
        try:
            response = await call_next(request)
            response.headers[config.request_id_header] = request_id
            if request.url.path.startswith("/usuario/"):
                response.headers["Cache-Control"] = "no-store"
            logger.info(
                "http_request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                },
            )
            return response
        finally:
            request_id_context.reset(token)

    @application.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


settings = get_settings()
configure_logging(settings.log_level)
app = create_app(settings)
