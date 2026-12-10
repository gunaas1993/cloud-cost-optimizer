"""Live AWS scans (R2.2 to R2.6, design section 12.3).

`start` stores a queued scan and returns at once. `run` does the work in a background task:
collect, store the resources, mark unseen ones gone, then start an analysis. Failures end
the scan as `failed` with a message for people, never as an HTTP 500 (R2.4).
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.errors import NotFound
from app.models import Scan
from app.scanners.aws import ScanError, ScanResult, collect
from app.services.analysis import AnalysisInProgress, AnalysisService
from app.services.resources import mark_unseen_gone, upsert_resources

logger = logging.getLogger("cco.scans")

Collector = Callable[..., ScanResult]
FINAL_STATUSES = ("succeeded", "failed")


class ScanService:
    # One scan at a time per process, so two scans never upsert the same rows at once.
    _lock = threading.Lock()

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        analysis: AnalysisService,
        clock: Callable[[], datetime],
        lookback_days: int = 14,
        collector: Collector = collect,
    ) -> None:
        self.session_factory = session_factory
        self.analysis = analysis
        self.clock = clock
        self.lookback_days = lookback_days
        self.collector = collector

    def start(self, regions: list[str]) -> Scan:
        with self.session_factory() as session:
            scan = Scan(provider="aws", regions=list(dict.fromkeys(regions)), status="queued")
            session.add(scan)
            session.commit()
            return scan

    def run(self, scan_id: int) -> None:
        """Do the scan. Meant for a background task: it never raises."""
        with self._lock:
            try:
                succeeded = self._scan(scan_id)
            except Exception:
                logger.exception("Scan failed unexpectedly", extra={"scan_id": scan_id})
                self._fail(scan_id, "The scan failed unexpectedly. The server log has the details.")
                return
        if succeeded:
            self._analyze(scan_id)

    def _scan(self, scan_id: int) -> bool:
        with self.session_factory() as session:
            scan = session.get(Scan, scan_id)
            if scan is None:
                return False
            scan.status = "running"
            scan.started_at = self.clock()
            session.commit()
            try:
                result = self.collector(
                    scan.regions, now=self.clock(), lookback_days=self.lookback_days
                )
            except ScanError as error:
                logger.warning("Scan failed", extra={"scan_id": scan_id, "error": str(error)})
                self._finish(session, scan, "failed", error=str(error))
                return False
            now = self.clock()
            seen = upsert_resources(
                session,
                "aws",
                result.account_id,
                result.records,
                source="scan",
                now=now,
                scan_id=scan.id,
            )
            mark_unseen_gone(
                session, "aws", result.account_id, seen, source="scan", regions=scan.regions
            )
            scan.account_id = result.account_id
            scan.resources_found = len(seen)
            self._finish(session, scan, "succeeded")
            return True

    def _finish(self, session: Session, scan: Scan, status: str, error: str | None = None) -> None:
        scan.status = status
        scan.error = error
        scan.finished_at = self.clock()
        session.commit()

    def _fail(self, scan_id: int, message: str) -> None:
        with self.session_factory() as session:
            scan = session.get(Scan, scan_id)
            if scan is not None and scan.status not in FINAL_STATUSES:
                self._finish(session, scan, "failed", error=message)

    def _analyze(self, scan_id: int) -> None:
        try:
            self.analysis.run("scan", scan_id=scan_id)
        except AnalysisInProgress:
            logger.warning("Analysis after scan skipped: another run is in progress")

    def get(self, scan_id: int) -> Scan:
        with self.session_factory() as session:
            scan = session.get(Scan, scan_id)
            if scan is None:
                raise NotFound(f"Scan {scan_id} does not exist.")
            return scan

    def list_page(self, page: int, page_size: int) -> tuple[list[Scan], int]:
        with self.session_factory() as session:
            total = session.scalar(select(func.count()).select_from(Scan)) or 0
            rows = session.scalars(
                select(Scan)
                .order_by(Scan.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            return list(rows), total
