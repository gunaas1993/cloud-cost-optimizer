"""Live AWS scans (R2.2 to R2.6, design sections 2.4 and 12.3).

`start` stores a queued scan and returns at once. `run` does the work in a background task:
collect, store the resources, mark unseen ones gone, and run an analysis. Only then does
the scan become `succeeded`, so a dashboard that sees it finished also sees the new
findings. Failures end the scan as `failed` with a message for people, never as an HTTP
500 (R2.4).
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.errors import NotFound
from app.models import Scan
from app.scanners.aws import ScanError, ScanResult, collect
from app.services.analysis import AnalysisInProgress, AnalysisService
from app.services.pagination import page_of
from app.services.resources import mark_unseen_gone, upsert_resources

logger = logging.getLogger("cco.scans")

Collector = Callable[..., ScanResult]
UNFINISHED = ("queued", "running")
# A scan runs in the background, so it can wait for another analysis to finish.
ANALYSIS_WAIT_SECONDS = 600
UNEXPECTED = "The scan failed unexpectedly. The server log has the details."
RESTARTED = "The server restarted before the scan finished. Start the scan again."


def fail_unfinished_scans(session_factory: sessionmaker[Session], now: datetime) -> int:
    """Mark scans a previous process left queued or running as failed. Returns the count.

    Call at startup: their background tasks died with the process, and a dashboard would
    otherwise poll them forever.
    """
    with session_factory() as session:
        result = session.execute(
            update(Scan)
            .where(Scan.status.in_(UNFINISHED))
            .values(status="failed", error=RESTARTED, finished_at=now)
        )
        session.commit()
        return result.rowcount


class ScanService:
    """Starts scans, runs them in the background, and reports their status."""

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
        """Store a queued scan of these regions (duplicates dropped) and return it."""
        with self.session_factory() as session:
            scan = Scan(provider="aws", regions=list(dict.fromkeys(regions)), status="queued")
            session.add(scan)
            session.commit()
            return scan

    def run(self, scan_id: int) -> None:
        """Do the scan, then the analysis. Meant for a background task: it never raises."""
        with self._lock:
            try:
                if self._collect_and_store(scan_id):
                    self._analyze(scan_id)
                    self._finish(scan_id, "succeeded")
            except Exception:
                logger.exception("Scan failed unexpectedly", extra={"scan_id": scan_id})
                self._finish(scan_id, "failed", UNEXPECTED)

    def get(self, scan_id: int) -> Scan:
        """One scan. Raises NotFound."""
        with self.session_factory() as session:
            scan = session.get(Scan, scan_id)
            if scan is None:
                raise NotFound(f"Scan {scan_id} does not exist.")
            return scan

    def list_page(self, page: int, page_size: int) -> tuple[list[Scan], int]:
        """One page of scans, newest first, and the total count."""
        with self.session_factory() as session:
            return page_of(session, select(Scan).order_by(Scan.id.desc()), page, page_size)

    def _collect_and_store(self, scan_id: int) -> bool:
        """Collect and store the inventory. Returns False when the scan ended as failed."""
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
                self._set_final(session, scan, "failed", str(error))
                return False
            seen = upsert_resources(
                session,
                "aws",
                result.account_id,
                result.records,
                source="scan",
                now=self.clock(),
                scan_id=scan.id,
            )
            mark_unseen_gone(
                session, "aws", result.account_id, seen, source="scan", regions=scan.regions
            )
            scan.account_id = result.account_id
            scan.resources_found = len(seen)
            session.commit()
            return True

    def _analyze(self, scan_id: int) -> None:
        try:
            self.analysis.run("scan", scan_id=scan_id, wait_seconds=ANALYSIS_WAIT_SECONDS)
        except AnalysisInProgress:
            logger.warning("Analysis after scan skipped: another run did not finish in time")

    def _finish(self, scan_id: int, status: str, error: str | None = None) -> None:
        with self.session_factory() as session:
            scan = session.get(Scan, scan_id)
            if scan is not None:
                self._set_final(session, scan, status, error)

    def _set_final(self, session: Session, scan: Scan, status: str, error: str | None) -> None:
        """Set a final status and commit, unless the scan already has one."""
        if scan.status in UNFINISHED:
            scan.status = status
            scan.error = error
            scan.finished_at = self.clock()
            session.commit()
