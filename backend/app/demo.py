"""Demo data: load the bundled samples and run one analysis (R8.3)."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.errors import NotFound
from app.models import AnalysisRun
from app.services.analysis import AnalysisService
from app.services.ingestion import IngestionService

DEMO_FILES = (
    "aws_cur2_2026-11.csv.gz",
    "azure_cost_export_2026-11.csv",
    "aws_inventory.json",
    "azure_inventory.json",
)


def seed(
    session: Session,
    analysis: AnalysisService,
    clock: Callable[[], datetime],
    samples_dir: Path,
    max_upload_mb: int = 50,
) -> AnalysisRun:
    """Load one billing file per provider and both inventories, then run one analysis.

    Every file is checked first, so a missing sample stores nothing. Raises NotFound.
    """
    paths = [samples_dir / name for name in DEMO_FILES]
    if missing := [path.name for path in paths if not path.is_file()]:
        raise NotFound(f"Sample files missing from {samples_dir}: {', '.join(missing)}.")
    service = IngestionService(session, analysis, clock, max_upload_mb)
    for path in paths:
        with path.open("rb") as handle:
            service.ingest(handle, path.name, force=True, auto_analyze=False)
    return analysis.run("demo", wait_seconds=60)
