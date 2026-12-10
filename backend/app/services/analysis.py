"""Analysis runs (design section 8.2).

Task T1.6 needs a run record after each ingestion. Task T2.7 adds the rules engine.
"""

import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from app.errors import Conflict
from app.models import AnalysisRun

_LOCK = threading.Lock()


class AnalysisInProgress(Conflict):
    code = "analysis_in_progress"


class AnalysisService:
    def __init__(self, session_factory: sessionmaker[Session], clock: Callable[[], datetime]):
        self.session_factory = session_factory
        self.clock = clock

    def run(
        self, trigger: str, ingestion_id: int | None = None, scan_id: int | None = None
    ) -> AnalysisRun:
        if not _LOCK.acquire(blocking=False):
            raise AnalysisInProgress("Another analysis run is in progress.")
        try:
            with self.session_factory() as session:
                run = AnalysisRun(
                    trigger=trigger,
                    ingestion_id=ingestion_id,
                    scan_id=scan_id,
                    status="succeeded",
                    started_at=self.clock(),
                    finished_at=self.clock(),
                )
                session.add(run)
                session.commit()
                return run
        finally:
            _LOCK.release()
