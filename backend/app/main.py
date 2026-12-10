"""App factory: middleware, routers, health checks, and the built dashboard."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api.deps import require_api_key, system_clock
from app.api.v1 import analyses, findings, ingestions, insights, meta, remediation, scans
from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker, run_migrations
from app.errors import Unavailable, install_error_handlers
from app.logging_config import configure_logging
from app.middleware import RequestContextMiddleware, UploadSizeLimitMiddleware
from app.scanners.aws import collect
from app.schemas import ErrorOut, ReadyOut
from app.services.scans import fail_unfinished_scans
from app.static import mount_dashboard

API_PREFIX = "/api/v1"
# Every /api/v1 operation can fail these ways, with the error envelope (R6.2, R6.5).
COMMON_ERRORS: dict[int | str, dict] = {401: {"model": ErrorOut}, 422: {"model": ErrorOut}}
logger = logging.getLogger("cco.health")


def create_app(
    settings: Settings | None = None, clock: Callable[[], datetime] = system_clock
) -> FastAPI:
    """Build the app: database, middleware, routers, health checks, and the dashboard.

    Settings come from the environment unless given. Tests pass a fixed `clock`.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        run_migrations(settings.database_url)
        if failed := fail_unfinished_scans(app.state.sessionmaker, clock()):
            logging.getLogger("cco.scans").warning(
                "Scans left unfinished by a restart marked failed", extra={"count": failed}
            )
        yield
        app.state.engine.dispose()

    app = FastAPI(
        lifespan=lifespan,
        title="Cloud Cost Optimizer API",
        version=__version__,
        description=(
            "Finds idle and orphaned cloud resources from billing exports, inventories, "
            "and read-only scans, prices them, and generates remediation commands."
        ),
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(app.state.engine)
    app.state.clock = clock
    # Tests replace the collector with one backed by moto or a stub.
    app.state.scan_collector = collect
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(
        UploadSizeLimitMiddleware,
        path=f"{API_PREFIX}/ingestions",
        max_bytes=settings.max_upload_mb * 1024 * 1024,
    )
    # Added last, so it is the outermost layer: CORS responses and 500s get a request ID too.
    app.add_middleware(RequestContextMiddleware)

    @app.get("/healthz", tags=["health"], summary="Liveness check")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(
        "/readyz",
        tags=["health"],
        response_model=ReadyOut,
        responses={503: {"model": ErrorOut}},
        summary="Readiness check: the database answers a query",
    )
    def readyz(request: Request) -> ReadyOut:
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            logger.warning("Database check failed", extra={"error": type(error).__name__})
            raise Unavailable("The database is not reachable.") from error
        return ReadyOut(status="ready")

    for module in (ingestions, scans, analyses, findings, insights, remediation, meta):
        app.include_router(
            module.router,
            prefix=API_PREFIX,
            dependencies=[Depends(require_api_key)],
            responses=COMMON_ERRORS,
        )
    mount_dashboard(app, Path(settings.static_dir))
    return app


app = create_app()
