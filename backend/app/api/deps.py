"""Shared FastAPI dependencies."""

import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Query, Request, Security
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session
from app.errors import Unauthorized
from app.rules.context import RuleThresholds
from app.services.analysis import AnalysisService
from app.services.scans import ScanService

SessionDep = Annotated[Session, Depends(get_session)]


def system_clock() -> datetime:
    return datetime.now(UTC)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_clock(request: Request) -> Callable[[], datetime]:
    return request.app.state.clock


def get_analysis(request: Request) -> AnalysisService:
    settings: Settings = request.app.state.settings
    return AnalysisService(
        request.app.state.sessionmaker,
        request.app.state.clock,
        RuleThresholds.from_settings(settings),
    )


def get_scans(request: Request) -> ScanService:
    settings: Settings = request.app.state.settings
    return ScanService(
        request.app.state.sessionmaker,
        get_analysis(request),
        request.app.state.clock,
        lookback_days=settings.rule_ec2_idle_lookback_days,
        collector=request.app.state.scan_collector,
    )


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
ClockDep = Annotated[Callable[[], datetime], Depends(get_clock)]
AnalysisDep = Annotated[AnalysisService, Depends(get_analysis)]
ScanDep = Annotated[ScanService, Depends(get_scans)]


class Paging:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> None:
        self.page = page
        self.page_size = page_size


PagingDep = Annotated[Paging, Depends()]


api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Required only when the server sets CCO_API_KEY.",
)


def require_api_key(
    request: Request, given: Annotated[str | None, Security(api_key_header)]
) -> None:
    """R6.5: when CCO_API_KEY is set, every /api/v1 request must send it in X-API-Key."""
    expected: str = request.app.state.settings.api_key
    if not expected:
        return
    if given is None:
        raise Unauthorized("This server requires an API key in the X-API-Key header.")
    if not secrets.compare_digest(given.encode(), expected.encode()):
        raise Unauthorized("The API key is not valid.")
