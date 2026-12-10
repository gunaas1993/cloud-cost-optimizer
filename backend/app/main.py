"""App factory: middleware, routers, and (from task T5.6) the built dashboard."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import system_clock
from app.api.v1 import analyses, findings, ingestions, insights, remediation
from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker, run_migrations
from app.errors import install_error_handlers
from app.logging_config import configure_logging
from app.middleware import RequestContextMiddleware

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings | None = None, clock: Callable[[], datetime] = system_clock
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        run_migrations(settings.database_url)
        yield
        app.state.engine.dispose()

    app = FastAPI(
        lifespan=lifespan,
        title="Cloud Cost Optimizer API",
        version="0.1.0",
        description=(
            "Finds idle and orphaned cloud resources from billing exports, inventories, "
            "and read-only scans, prices them, and generates remediation commands."
        ),
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(app.state.engine)
    app.state.clock = clock
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    # Added last, so it is the outermost layer: CORS responses and 500s get a request ID too.
    app.add_middleware(RequestContextMiddleware)

    @app.get("/healthz", tags=["health"], summary="Liveness check")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    for module in (ingestions, analyses, findings, insights, remediation):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
