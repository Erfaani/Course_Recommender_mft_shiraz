"""FastAPI application entrypoint."""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

import structlog
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1.labels import ALL_LABELS
from app.api.v1.routers import admin, admin_content, auth, courses, wizard
from app.api.v1.schemas import HealthOut
from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine, get_session_factory
from app.llm.provider import get_llm_provider
from app.nlp.embeddings import get_embedding_backend
from app.nlp.vector_store import get_vector_store
from app.services.recommendation_service import count_active_courses

logger = structlog.get_logger(__name__)

APP_VERSION = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Validate configuration and warm dependencies on startup.

    Configuration is validated *before* the server accepts traffic, so a
    misconfigured deployment fails immediately and visibly rather than serving
    subtly wrong recommendations.
    """
    configure_logging()
    settings.validate_runtime()
    logger.info(
        "app.starting",
        environment=settings.ENVIRONMENT,
        version=APP_VERSION,
        embedding_model=settings.EMBEDDING_MODEL,
        vector_backend=settings.VECTOR_BACKEND.value,
        llm_provider=settings.LLM_PROVIDER.value,
    )
    yield
    await dispose_engine()
    provider = get_llm_provider()
    await provider.aclose()
    logger.info("app.stopped")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=APP_VERSION,
    description=(
        "AI-powered course recommendation platform for MFT Shiraz. "
        "Runs entirely on local open-source models; commercial LLM providers are "
        "optional enhancements."
    ),
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    # Let the browser read the session id the server assigns.
    expose_headers=["X-Session-Id", "X-Request-Id"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def request_context(request: Request, call_next) -> Response:
    """Attach a request id, bind logging context, and time the request."""
    request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
    structlog.contextvars.bind_contextvars(
        request_id=request_id, path=request.url.path, method=request.method
    )
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # Logged with full context here; the handler below shapes the response.
        logger.exception("request.unhandled_error")
        raise
    finally:
        structlog.contextvars.unbind_contextvars("request_id", "path", "method")

    duration_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Response-Time-Ms"] = f"{duration_ms:.1f}"
    if duration_ms > 2000:
        logger.warning("request.slow", duration_ms=round(duration_ms, 1))
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return a Persian error message without leaking internals.

    The detail is logged, never returned: a stack trace or SQL fragment in a
    response body is an information disclosure.
    """
    logger.exception("app.unhandled_exception", error=str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "خطای غیرمنتظره‌ای رخ داد. لطفاً بعداً تلاش کنید."},
    )


# ------------------------------------------------------------------- routing

api = APIRouter(prefix=settings.API_V1_PREFIX)
api.include_router(wizard.router)
api.include_router(courses.router)
api.include_router(auth.router)
api.include_router(admin.router)
api.include_router(admin_content.router)


@api.get("/labels", tags=["meta"])
async def get_labels() -> dict[str, dict[str, str]]:
    """Persian labels for every enum, so the client stays in sync at runtime."""
    return ALL_LABELS


app.include_router(api)


@app.get("/health", response_model=HealthOut, tags=["meta"])
async def health() -> HealthOut:
    """Liveness and readiness probe.

    Reports each dependency separately rather than a single boolean: the API
    remains useful for browsing when the vector index is cold, and an operator
    needs to see *which* component is degraded.
    """
    database_ok = False
    courses_indexed = 0
    try:
        async with get_session_factory()() as session:
            await session.execute(text("SELECT 1"))
            database_ok = True
            courses_indexed = await count_active_courses(session)
    except Exception as exc:  # noqa: BLE001 - health must never raise
        logger.warning("health.database_unavailable", error=str(exc))

    vector_ok = False
    try:
        get_vector_store().count()
        vector_ok = True
    except Exception as exc:  # noqa: BLE001
        logger.warning("health.vector_store_unavailable", error=str(exc))

    return HealthOut(
        status="ok" if database_ok else "degraded",
        version=APP_VERSION,
        environment=settings.ENVIRONMENT,
        database=database_ok,
        vector_store=vector_ok,
        embedding_model=get_embedding_backend().model_name,
        llm_provider=settings.LLM_PROVIDER.value,
        courses_indexed=courses_indexed,
    )
