"""/api/v1/rules, /api/v1/summary, and /api/v1/costs/trend."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import SessionDep, SettingsDep
from app.models import Finding
from app.rules.context import RuleThresholds
from app.rules.registry import RULES
from app.schemas import CostTrendOut, RuleOut, SummaryOut
from app.services.analysis import COUNTED_AS_WASTE
from app.services.summary import SummaryService

router = APIRouter(tags=["insights"])


@router.get("/rules", response_model=list[RuleOut], summary="Rules with thresholds in effect")
def list_rules(session: SessionDep, settings: SettingsDep) -> list[RuleOut]:
    thresholds = RuleThresholds.from_settings(settings)
    params = thresholds.params()
    counts = dict(
        session.execute(
            select(Finding.rule_id, func.count())
            .where(Finding.status.in_(COUNTED_AS_WASTE))
            .group_by(Finding.rule_id)
        ).all()
    )
    names = ["billing_window_days"]
    return [
        RuleOut(
            id=r.id,
            provider=r.provider,
            resource_type=r.resource_type,
            title=r.title,
            description=r.description,
            category=r.category,
            needs=r.needs,
            confidence=r.confidence,
            recommended_action=r.recommended_action,
            thresholds={n: params[n] for n in (*r.thresholds, *names)},
            enabled=r.id not in thresholds.rules_disabled,
            open_findings=counts.get(r.id, 0),
        )
        for r in RULES
    ]


@router.get("/summary", response_model=SummaryOut, summary="KPIs and waste breakdowns")
def get_summary(session: SessionDep) -> SummaryOut:
    return SummaryService(session).summary()


@router.get("/costs/trend", response_model=CostTrendOut, summary="Daily billed cost by service")
def cost_trend(
    session: SessionDep,
    group_by: Literal["service"] = "service",
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> CostTrendOut:
    return SummaryService(session).cost_trend(days)
