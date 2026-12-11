"""Analysis runs (design section 8.2). One run is one transaction."""

import logging
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.errors import Conflict
from app.ingest.records import ResourceRecord
from app.models import AnalysisRun, Finding, Resource
from app.pricing import attribute_cost, money, severity
from app.rules.base import FindingDraft
from app.rules.context import CostIndex, RuleContext, RuleThresholds, eip_alternate_keys
from app.rules.registry import evaluate_all
from app.schemas import Trigger
from app.services.pagination import page_of

logger = logging.getLogger("cco.analysis")

# One Uvicorn worker runs the app, so a process lock prevents overlapping runs.
_LOCK = threading.Lock()

ACTIVE = ("open", "acknowledged", "suppressed")
COUNTED_AS_WASTE = ("open", "acknowledged")


class AnalysisInProgress(Conflict):
    """Another analysis run holds the lock (409 analysis_in_progress)."""

    code = "analysis_in_progress"


class AnalysisService:
    """Runs the rules over the stored data and keeps findings up to date (design 8.2)."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Callable[[], datetime],
        thresholds: RuleThresholds | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.clock = clock
        self.thresholds = thresholds or RuleThresholds()

    def run(
        self,
        trigger: Trigger,
        ingestion_id: int | None = None,
        scan_id: int | None = None,
        *,
        wait_seconds: float = 0,
    ) -> AnalysisRun:
        """Evaluate every enabled rule and update findings in one transaction.

        Only one run happens at a time. A caller can wait up to `wait_seconds` for a running
        one to finish; without a wait, or when the wait runs out, this raises
        AnalysisInProgress. A rule or database error is not raised: the run is stored and
        returned with status `failed`.
        """
        acquired = _LOCK.acquire(timeout=wait_seconds) if wait_seconds > 0 else _LOCK.acquire(False)
        if not acquired:
            raise AnalysisInProgress("Another analysis run is in progress.")
        try:
            return self._run(trigger, ingestion_id, scan_id)
        finally:
            _LOCK.release()

    def list_runs(self, page: int, page_size: int) -> tuple[list[AnalysisRun], int]:
        """One page of analysis runs, newest first, and the total count."""
        with self.session_factory() as session:
            stmt = select(AnalysisRun).order_by(
                AnalysisRun.started_at.desc(), AnalysisRun.id.desc()
            )
            return page_of(session, stmt, page, page_size)

    def _run(self, trigger: Trigger, ingestion_id: int | None, scan_id: int | None) -> AnalysisRun:
        started = self.clock()
        with self.session_factory() as session:
            try:
                run = AnalysisRun(
                    trigger=trigger,
                    ingestion_id=ingestion_id,
                    scan_id=scan_id,
                    status="running",
                    params=self.thresholds.params(),
                    started_at=started,
                )
                session.add(run)
                session.flush()
                self._evaluate(session, run)
                session.commit()
                return run
            except Exception as error:
                session.rollback()
                logger.exception("analysis run failed")
                failed = AnalysisRun(
                    trigger=trigger,
                    ingestion_id=ingestion_id,
                    scan_id=scan_id,
                    status="failed",
                    error=f"{type(error).__name__}: {error}"[:2000],
                    params=self.thresholds.params(),
                    started_at=started,
                    finished_at=self.clock(),
                )
                session.add(failed)
                session.commit()
                return failed

    def build_context(self, session: Session, now: datetime) -> RuleContext:
        """What the rules read: live resources, every known key (gone too), and costs."""
        rows = session.scalars(select(Resource)).all()
        records = {row.id: _record(row) for row in rows}
        by_type: dict[str, list[ResourceRecord]] = {}
        for row in rows:
            if not row.gone:
                by_type.setdefault(row.resource_type, []).append(records[row.id])
        known = {r.resource_key for r in records.values()} | eip_alternate_keys(records.values())
        return RuleContext(
            resources_by_type=by_type,
            known_keys=known,
            costs=CostIndex.build(session, self.thresholds.billing_window_days),
            now=now,
            thresholds=self.thresholds,
        )

    def _evaluate(self, session: Session, run: AnalysisRun) -> None:
        now = self.clock()
        ctx = self.build_context(session, now)
        drafts = evaluate_all(ctx)
        by_fingerprint = {d.fingerprint: d for d in drafts}

        existing = {
            f.fingerprint: f
            for f in session.scalars(
                select(Finding).where(
                    or_(Finding.fingerprint.in_(list(by_fingerprint)), Finding.status.in_(ACTIVE))
                )
            )
        }
        new = 0
        for fingerprint, draft in by_fingerprint.items():
            finding = existing.get(fingerprint)
            if finding is None:
                finding = Finding(fingerprint=fingerprint, status="open", first_seen_at=now)
                session.add(finding)
                new += 1
            elif finding.status == "resolved":
                finding.status = "open"
                finding.status_reason = None
                finding.resolved_at = None
            self._apply(finding, draft, ctx, run, now)

        disabled = set(self.thresholds.rules_disabled)
        # A resource row that still exists (gone or not) means someone fixed the waste.
        # No row means the data behind the finding was deleted.
        known_resources = {
            tuple(row)
            for row in session.execute(
                select(Resource.provider, Resource.account_id, Resource.resource_key)
            )
        }
        resolved = 0
        for fingerprint, finding in existing.items():
            if fingerprint in by_fingerprint or finding.status not in ACTIVE:
                continue
            if finding.rule_id in disabled:
                continue  # findings of disabled rules keep their status
            key = (finding.provider, finding.account_id, finding.resource_key)
            finding.status = "resolved"
            finding.status_reason = "remediated" if key in known_resources else "data_removed"
            finding.resolved_at = now
            resolved += 1

        session.flush()
        totals = summarize(session)
        run.findings_new = new
        run.findings_resolved = resolved
        run.findings_open = totals["open"]
        run.total_monthly_waste = totals["waste"]
        run.realized_monthly_savings = totals["savings"]
        run.status = "succeeded"
        run.finished_at = self.clock()

    @staticmethod
    def _apply(
        finding: Finding, draft: FindingDraft, ctx: RuleContext, run: AnalysisRun, now: datetime
    ) -> None:
        """Copy a priced draft onto its finding, with a Cost basis evidence item at the end."""
        priced = attribute_cost(draft, ctx.costs)
        finding.rule_id = draft.rule_id
        finding.category = draft.category
        finding.provider = draft.provider
        finding.account_id = draft.account_id
        finding.region = draft.region
        finding.resource_key = draft.resource_key
        finding.resource_id = draft.resource_id
        finding.resource_type = draft.resource_type
        finding.resource_name = draft.resource_name
        finding.title = draft.title
        finding.confidence = draft.confidence
        finding.recommended_action = draft.recommended_action
        finding.monthly_cost = priced.monthly_cost
        finding.cost_source = priced.cost_source
        finding.severity = severity(priced.monthly_cost)
        finding.evidence = [asdict(e) for e in draft.evidence] + [
            {"label": "Cost basis", "value": priced.basis}
        ]
        finding.last_seen_at = now
        finding.last_run_id = run.id


def summarize(session: Session) -> dict[str, Decimal | int]:
    """Open count, monthly waste, and realized savings, as GET /summary reports them."""
    open_count, waste = session.execute(
        select(func.count(), func.coalesce(func.sum(Finding.monthly_cost), 0)).where(
            Finding.status.in_(COUNTED_AS_WASTE)
        )
    ).one()
    savings = session.scalar(
        select(func.coalesce(func.sum(Finding.monthly_cost), 0)).where(
            Finding.status == "resolved", Finding.status_reason == "remediated"
        )
    )
    return {
        "open": int(open_count),
        "waste": money(Decimal(str(waste))),
        "savings": money(Decimal(str(savings))),
    }


def _record(row: Resource) -> ResourceRecord:
    """A resource row as the record shape the rules read."""
    return ResourceRecord(
        provider=row.provider,
        account_id=row.account_id,
        resource_key=row.resource_key,
        resource_id=row.resource_id,
        resource_type=row.resource_type,
        region=row.region,
        name=row.name,
        state=row.state,
        attached_to=row.attached_to,
        size_gb=row.size_gb,
        created_at=row.created_at,
        attributes=row.attributes or {},
        metrics=row.metrics or {},
        tags=row.tags or {},
    )
