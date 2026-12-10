"""Shared FastAPI dependencies."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session
from app.rules.context import RuleThresholds
from app.services.analysis import AnalysisService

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


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
ClockDep = Annotated[Callable[[], datetime], Depends(get_clock)]
AnalysisDep = Annotated[AnalysisService, Depends(get_analysis)]


class Paging:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> None:
        self.page = page
        self.page_size = page_size


PagingDep = Annotated[Paging, Depends()]
