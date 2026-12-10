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
    """Load one billing file per provider and both inventories, then run one analysis."""
    service = IngestionService(session, analysis, clock, max_upload_mb)
    for name in DEMO_FILES:
        path = samples_dir / name
        if not path.is_file():
            raise NotFound(f"Sample file {name} is missing from {samples_dir}.")
        with path.open("rb") as handle:
            service.ingest(handle, name, force=True, auto_analyze=False)
    return analysis.run("demo")
