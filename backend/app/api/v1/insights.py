"""/api/v1/rules, /api/v1/summary, and /api/v1/costs/trend."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import SettingsDep, SummaryDep
from app.rules.context import RuleThresholds
from app.schemas import CostTrendOut, RuleOut, SummaryOut

router = APIRouter(tags=["insights"])


@router.get("/rules", response_model=list[RuleOut], summary="Rules with thresholds in effect")
def list_rules(summary: SummaryDep, settings: SettingsDep) -> list[RuleOut]:
    return summary.rules(RuleThresholds.from_settings(settings))


@router.get("/summary", response_model=SummaryOut, summary="KPIs and waste breakdowns")
def get_summary(summary: SummaryDep) -> SummaryOut:
    return summary.summary()


@router.get("/costs/trend", response_model=CostTrendOut, summary="Daily billed cost by service")
def cost_trend(
    summary: SummaryDep,
    group_by: Literal["service"] = "service",
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> CostTrendOut:
    return summary.cost_trend(days)
