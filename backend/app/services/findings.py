"""Finding queries and status changes (design sections 8.2 and 12.6)."""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Select, String, func, or_, select
from sqlalchemy.orm import Session

from app.errors import NotFound, Unprocessable
from app.models import Finding
from app.remediation.generator import generate
from app.remediation.script import render
from app.rules.registry import get_rule
from app.schemas import FindingOut, RemediationOut

SORT_COLUMNS = {
    "monthly_cost": Finding.monthly_cost,
    "first_seen_at": Finding.first_seen_at,
    "last_seen_at": Finding.last_seen_at,
    "rule_id": Finding.rule_id,
    "provider": Finding.provider,
    "region": Finding.region,
    "status": Finding.status,
    "resource_id": Finding.resource_id,
}
ALLOWED = {
    "open": {"acknowledged", "suppressed"},
    "acknowledged": {"open", "suppressed"},
    "suppressed": {"open"},
    "resolved": set(),
}


def to_out(finding: Finding) -> FindingOut:
    out = FindingOut.model_validate(finding)
    rule = get_rule(finding.rule_id)
    out.rule_title = rule.title if rule else finding.rule_id
    return out


class FindingService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, finding_id: int) -> Finding:
        finding = self.session.get(Finding, finding_id)
        if finding is None:
            raise NotFound(f"Finding {finding_id} does not exist.")
        return finding

    def query(
        self,
        *,
        provider: str | None = None,
        rule_id: str | None = None,
        status: list[str] | None = None,
        region: str | None = None,
        account_id: str | None = None,
        min_cost: Decimal | None = None,
        q: str | None = None,
        sort: str = "-monthly_cost",
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Finding], int]:
        stmt: Select = select(Finding)
        if provider:
            stmt = stmt.where(Finding.provider == provider)
        if rule_id:
            stmt = stmt.where(Finding.rule_id == rule_id)
        if status:
            stmt = stmt.where(Finding.status.in_(status))
        if region:
            stmt = stmt.where(Finding.region == region)
        if account_id:
            stmt = stmt.where(Finding.account_id == account_id)
        if min_cost is not None:
            stmt = stmt.where(Finding.monthly_cost >= min_cost)
        if q:
            pattern = f"%{q.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Finding.resource_id).like(pattern),
                    func.lower(func.coalesce(Finding.resource_name, "")).like(pattern),
                )
            )
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        name = sort.lstrip("-")
        if name not in SORT_COLUMNS:
            raise Unprocessable(
                f"sort must be one of {', '.join(sorted(SORT_COLUMNS))}, optionally with '-'.",
                code="invalid_sort",
            )
        column = SORT_COLUMNS[name]
        if isinstance(column.type, String) and self.session.get_bind().dialect.name == "postgresql":
            # Byte order, as SQLite sorts. The server locale would otherwise ignore punctuation.
            column = column.collate("C")
        # NULL sorts as the smallest value on both databases.
        order = column.desc().nulls_last() if sort.startswith("-") else column.asc().nulls_first()
        tiebreak = Finding.id.desc() if sort.startswith("-") else Finding.id.asc()
        rows = self.session.scalars(
            stmt.order_by(order, tiebreak).offset((page - 1) * page_size).limit(page_size)
        ).all()
        return list(rows), total

    def set_status(self, finding_id: int, status: str, reason: str | None) -> Finding:
        finding = self.get(finding_id)
        reason = (reason or "").strip() or None
        if status == "suppressed" and not reason:
            raise Unprocessable(
                "A reason is required to suppress a finding.", code="reason_required"
            )
        if status != finding.status and status not in ALLOWED.get(finding.status, set()):
            raise Unprocessable(
                f"A {finding.status} finding cannot be set to {status}.",
                details={"from": finding.status, "to": status},
                code="invalid_transition",
            )
        finding.status = status
        finding.status_reason = reason
        self.session.commit()
        return finding

    def get_remediation(self, finding_id: int) -> RemediationOut:
        return generate(self.get(finding_id))

    def plan(self, finding_ids: list[int], clock: Callable[[], datetime]) -> str:
        wanted = list(dict.fromkeys(finding_ids))
        found = {
            f.id: f for f in self.session.scalars(select(Finding).where(Finding.id.in_(wanted)))
        }
        missing = [i for i in wanted if i not in found]
        if missing:
            raise Unprocessable(
                "Some finding IDs do not exist.",
                details={"unknown_ids": missing},
                code="unknown_findings",
            )
        items = [(found[i], generate(found[i])) for i in wanted]
        return render(items, clock())
