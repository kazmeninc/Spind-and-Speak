"""SPIN & SPEAK API application factory."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import error_envelope, register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_engine, get_engine

logger = logging.getLogger("spin_speak")

DESCRIPTION = """
Backend for **SPIN & SPEAK**, a public-speaking practice app: spin for a random
topic, speak against the clock, and track real progress over time.

### Authentication
`POST /api/v1/auth/login` returns a short-lived **access token** (JWT) and a
rotating **refresh token**. Send the access token as
`Authorization: Bearer <token>`. When it expires (`401 token_expired`), call
`POST /api/v1/auth/refresh` and store the new pair.

### Guests
Browsing topics, categories and `GET /api/v1/topics/random` work without an
account. Sessions, history, favorites, statistics and preferences require one.

### Errors
Every error uses one envelope:
`{"error": {"code": "...", "message": "...", "details": [...], "request_id": "..."}}`
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("startup", extra={"ctx": {"env": settings.app_env}})
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.app_debug)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    # Innermost first. CORS is added last so it is outermost and decorates
    # every response, including errors produced by the request middleware.
    app.add_middleware(RequestContextMiddleware, hsts=settings.is_production)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # explicit list, never "*"
        # Tokens travel in the Authorization header, not in cookies, so
        # credentialed (cookie) CORS is not needed and stays off.
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
        max_age=600,
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["Operations"], summary="Liveness probe")
    async def health():
        """The process is up. Does not touch the database."""
        return {"status": "ok", "version": settings.app_version}

    @app.get("/ready", tags=["Operations"], summary="Readiness probe")
    async def ready():
        """The service can reach its database and the schema is migrated."""
        try:
            async with get_engine().connect() as conn:
                await conn.execute(text("SELECT 1"))
                revision = (
                    await conn.execute(text("SELECT version_num FROM alembic_version"))
                ).scalar_one_or_none()
        except Exception:
            logger.exception("readiness_check_failed")
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=error_envelope("not_ready", "Database is not available"),
            )
        return {"status": "ready", "database": "ok", "schema_revision": revision}

    return app


app = create_app()
