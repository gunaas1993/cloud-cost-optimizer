"""KPIs, breakdowns, and the spend trend (R4.3, R4.4, design 12.7)."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, CostLineItem, Finding
from app.pricing import money
from app.schemas import AnalysisRunOut, BreakdownItem, CostTrendOut, SummaryOut, TrendPoint
from app.services.analysis import COUNTED_AS_WASTE, summarize
from app.services.findings import to_out


class SummaryService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _breakdown(self, column) -> list[BreakdownItem]:
        rows = self.session.execute(
            select(column, func.sum(Finding.monthly_cost), func.count())
            .where(Finding.status.in_(COUNTED_AS_WASTE))
            .group_by(column)
        ).all()
        items = [
            BreakdownItem(key=key or "unknown", monthly_cost=money(Decimal(str(cost))), count=n)
            for key, cost, n in rows
        ]
        return sorted(items, key=lambda i: (-i.monthly_cost, i.key))

    def summary(self) -> SummaryOut:
        totals = summarize(self.session)
        resolved = self.session.scalar(
            select(func.count()).select_from(Finding).where(Finding.status == "resolved")
        )
        top = self.session.scalars(
            select(Finding)
            .where(Finding.status.in_(COUNTED_AS_WASTE))
            .order_by(Finding.monthly_cost.desc(), Finding.id)
            .limit(10)
        ).all()
        last = self.session.scalar(select(AnalysisRun).order_by(AnalysisRun.id.desc()).limit(1))
        waste = Decimal(totals["waste"])
        return SummaryOut(
            total_monthly_waste=waste,
            annual_waste=money(waste * 12),
            open_findings=int(totals["open"]),
            resolved_findings=resolved or 0,
            realized_monthly_savings=Decimal(totals["savings"]),
            by_category=self._breakdown(Finding.category),
            by_provider=self._breakdown(Finding.provider),
            by_region=self._breakdown(Finding.region),
            by_account=self._breakdown(Finding.account_id),
            top_findings=[to_out(f) for f in top],
            last_analysis=AnalysisRunOut.model_validate(last) if last else None,
        )

    def cost_trend(self, days: int = 30) -> CostTrendOut:
        latest = self.session.scalar(
            select(func.max(CostLineItem.usage_end)).where(CostLineItem.charge_type == "usage")
        )
        if latest is None:
            return CostTrendOut(group_by="service", points=[])
        rows = self.session.execute(
            select(CostLineItem.usage_start, CostLineItem.service, func.sum(CostLineItem.cost))
            .where(
                CostLineItem.charge_type == "usage",
                CostLineItem.usage_start >= latest - timedelta(days=days),
            )
            .group_by(CostLineItem.usage_start, CostLineItem.service)
        ).all()
        daily: dict[tuple, Decimal] = defaultdict(Decimal)
        for start, service, cost in rows:
            daily[(start.date(), service or "unknown")] += Decimal(str(cost))
        points = [
            TrendPoint(date=day, key=service, cost=money(cost))
            for (day, service), cost in sorted(daily.items())
        ]
        return CostTrendOut(group_by="service", points=points)
