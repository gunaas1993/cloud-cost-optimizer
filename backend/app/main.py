"""App factory: middleware, routers, and (from task T5.6) the built dashboard."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.db import make_engine, make_sessionmaker, run_migrations
from app.logging_config import configure_logging

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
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
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz", tags=["health"], summary="Liveness check")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
