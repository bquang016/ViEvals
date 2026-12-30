"""FastAPI application factory with structured logging, correlation ID, and CORS (P1.3)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from vieval_backend.config import Settings, get_settings
from vieval_backend.db import build_engine, build_session_factory
from vieval_backend.errors import register_exception_handlers
from vieval_backend.routers import (
    artifacts,
    auth,
    dataset_resources,
    datasets,
    evaluations,
    health,
    integration_prep,
    mock_jobs,
    providers,
    reports,
    resources,
    reviews,
    runs,
    secrets,
    targets,
    traces,
)
from vieval_core.artifacts import LocalFilesystemArtifactStore
from vieval_core.logging import configure_structured_logging, correlation_id_ctx

logger = logging.getLogger("vieval_backend.http")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_structured_logging(cfg.log_level)

    app = FastAPI(
        title="ViEvals API",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
    )

    engine = build_engine(cfg.database_url)
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = build_session_factory(engine)
    app.state.artifact_store = LocalFilesystemArtifactStore(
        cfg.artifact_root,
        max_bytes=cfg.artifact_max_bytes,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def correlation_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        corr_id = request.headers.get("x-correlation-id") or f"corr_{uuid.uuid4().hex[:12]}"
        token = correlation_id_ctx.set(corr_id)
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = corr_id
            logger.info(
                "%s %s -> %s",
                request.method,
                request.url.path,
                response.status_code,
            )
            return response
        finally:
            correlation_id_ctx.reset(token)

    register_exception_handlers(app)

    api_prefix = "/api/v1"
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(resources.router, prefix=api_prefix)
    app.include_router(targets.router, prefix=api_prefix)
    app.include_router(providers.router, prefix=api_prefix)
    app.include_router(secrets.router, prefix=api_prefix)
    app.include_router(artifacts.router, prefix=api_prefix)
    app.include_router(mock_jobs.router, prefix=api_prefix)
    app.include_router(datasets.router, prefix=api_prefix)
    app.include_router(dataset_resources.router, prefix=api_prefix)
    app.include_router(integration_prep.router, prefix=api_prefix)
    app.include_router(runs.router, prefix=api_prefix)
    app.include_router(traces.router, prefix=api_prefix)
    app.include_router(evaluations.router, prefix=api_prefix)
    app.include_router(reviews.router, prefix=api_prefix)
    app.include_router(reports.router, prefix=api_prefix)

    return app
