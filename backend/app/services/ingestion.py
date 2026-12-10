"""Ingestion of billing exports and inventories (design section 7.5).

An upload is saved to a temporary file, parsed, and stored in one transaction. Then an
analysis runs, so the findings reflect the new data.
"""

import hashlib
import logging
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.errors import Conflict, NotFound, PayloadTooLarge, Unprocessable
from app.ingest.detect import SOURCE_TYPES, UnknownFormat, detect
from app.ingest.inventory import InvalidInventory, parse_inventory
from app.ingest.parsers import FileTooLarge, InvalidFile, Upload, open_upload, parse_rows
from app.ingest.records import CostLineItem as LineRecord
from app.ingest.records import RowError
from app.models import AnalysisRun, CostLineItem, Ingestion
from app.services.analysis import AnalysisInProgress, AnalysisService
from app.services.pagination import page_of
from app.services.resources import mark_unseen_gone, upsert_resources

logger = logging.getLogger("cco.ingestion")

BATCH_SIZE = 1000
MAX_ERROR_SAMPLES = 50
CHUNK = 1024 * 1024
MB = 1024 * 1024
# How long an upload waits for a running analysis before it gives up on its own run.
ANALYSIS_WAIT_SECONDS = 60


class IngestionService:
    """Stores, lists, and deletes ingestions, and runs analysis after each change."""

    def __init__(
        self,
        session: Session,
        analysis: AnalysisService,
        clock: Callable[[], datetime],
        max_upload_mb: int,
        max_uncompressed_mb: int = 1024,
    ) -> None:
        self.session = session
        self.analysis = analysis
        self.clock = clock
        self.max_bytes = max_upload_mb * MB
        self.max_uncompressed_bytes = max_uncompressed_mb * MB

    # ------------------------------------------------------------------ public API

    def ingest(
        self,
        stream: BinaryIO,
        filename: str,
        source_type: str | None = None,
        force: bool = False,
        auto_analyze: bool = True,
    ) -> tuple[Ingestion, int | None]:
        """Store one upload and, unless `auto_analyze` is off, run an analysis.

        `source_type` skips format detection. `force` replaces an earlier upload of the same
        bytes. Returns the ingestion and the ID of the analysis run that followed (None when
        no run happened). Raises Conflict (409) for a duplicate file without `force`,
        PayloadTooLarge (413) for a file over the size limits, and Unprocessable (422) for
        an unreadable file, an unknown format, an invalid inventory, or no valid row.
        """
        if source_type is not None and source_type not in SOURCE_TYPES:
            raise Unprocessable(
                f"source_type must be one of {', '.join(SOURCE_TYPES)}.", code="invalid_source_type"
            )
        with tempfile.TemporaryDirectory(prefix="cco-upload-") as workdir:
            path = Path(workdir) / "upload"
            sha256 = self._save(stream, path)
            ingestion = self._ingest_file(path, filename, sha256, source_type, force)
        run_id = self._analyze(ingestion.id) if auto_analyze else None
        return ingestion, run_id

    def delete(self, ingestion_id: int) -> None:
        """Delete an ingestion with its rows (and resources), then run an analysis."""
        ingestion = self.session.get(Ingestion, ingestion_id)
        if ingestion is None:
            raise NotFound(f"Ingestion {ingestion_id} does not exist.")
        self.session.delete(ingestion)
        self.session.commit()
        self._analyze(None)

    def get(self, ingestion_id: int) -> Ingestion:
        """One ingestion. Raises NotFound."""
        ingestion = self.session.get(Ingestion, ingestion_id)
        if ingestion is None:
            raise NotFound(f"Ingestion {ingestion_id} does not exist.")
        return ingestion

    def list_page(self, page: int, page_size: int) -> tuple[list[Ingestion], int]:
        """One page of ingestions, newest first, and the total count."""
        stmt = select(Ingestion).order_by(Ingestion.created_at.desc(), Ingestion.id.desc())
        return page_of(self.session, stmt, page, page_size)

    def latest_run_ids(self, ingestion_ids: list[int]) -> dict[int, int]:
        """The newest analysis run triggered by each of these ingestions, by ingestion ID."""
        if not ingestion_ids:
            return {}
        rows = self.session.execute(
            select(AnalysisRun.ingestion_id, func.max(AnalysisRun.id))
            .where(AnalysisRun.ingestion_id.in_(ingestion_ids))
            .group_by(AnalysisRun.ingestion_id)
        ).all()
        return {ingestion_id: run_id for ingestion_id, run_id in rows}

    # ------------------------------------------------------------------ steps

    def _save(self, stream: BinaryIO, path: Path) -> str:
        """Copy the upload to a temp file, counting bytes and hashing (413 past the limit)."""
        digest = hashlib.sha256()
        size = 0
        with path.open("wb") as out:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > self.max_bytes:
                    raise PayloadTooLarge(
                        f"The file is larger than {self.max_bytes // MB} MB.",
                        details={"max_bytes": self.max_bytes},
                    )
                digest.update(chunk)
                out.write(chunk)
        return digest.hexdigest()

    def _ingest_file(
        self, path: Path, filename: str, sha256: str, source_type: str | None, force: bool
    ) -> Ingestion:
        session = self.session
        existing = session.scalar(select(Ingestion).where(Ingestion.sha256 == sha256))
        if existing is not None and not force:
            raise Conflict(
                f"This file was already ingested as ingestion {existing.id}. "
                "Send force=true to replace it.",
                details={"ingestion_id": existing.id},
                code="duplicate_file",
            )
        try:
            if existing is not None:
                # Replace the earlier upload in the same transaction (design 7.5).
                session.delete(existing)
                session.flush()
            with open_upload(path, self.max_uncompressed_bytes) as upload:
                kind = self._detect(upload, source_type)
                ingestion = Ingestion(
                    filename=filename[:255] or "upload",
                    source_type=kind,
                    sha256=sha256,
                    status="pending",
                    created_at=self.clock(),
                )
                session.add(ingestion)
                session.flush()
                if kind == "inventory":
                    self._load_inventory(ingestion, upload)
                else:
                    self._load_billing(ingestion, upload)
        except (InvalidFile, UnknownFormat, InvalidInventory) as error:
            session.rollback()
            raise self._as_422(error) from None
        except FileTooLarge as error:
            session.rollback()
            raise PayloadTooLarge(str(error), details={"max_bytes": error.max_bytes}) from None
        except Exception:
            session.rollback()
            raise

        if ingestion.rows_ingested == 0:
            details = {"ingestion_id": None, "errors_sample": ingestion.errors_sample}
            if force:
                session.rollback()  # keep the earlier ingestion (R1.8)
            else:
                session.commit()  # store the failed ingestion (R1.6)
                details["ingestion_id"] = ingestion.id
            raise Unprocessable("No row in the file is valid.", details, code="no_valid_rows")
        session.commit()
        logger.info(
            "ingestion stored",
            extra={
                "ingestion_id": ingestion.id,
                "source_type": ingestion.source_type,
                "rows_ingested": ingestion.rows_ingested,
                "rows_rejected": ingestion.rows_rejected,
            },
        )
        return ingestion

    @staticmethod
    def _detect(upload: Upload, source_type: str | None) -> str:
        if upload.inventory is not None:
            if source_type not in (None, "inventory"):
                raise Unprocessable(
                    f"The file is a CCO inventory, but source_type is {source_type}.",
                    code="source_type_mismatch",
                )
            return "inventory"
        if source_type == "inventory":
            raise InvalidInventory(["The file is not a CCO inventory document."])
        return source_type or detect(upload.headers)

    @staticmethod
    def _as_422(error: Exception) -> Unprocessable:
        if isinstance(error, UnknownFormat):
            return Unprocessable(
                "The file format is not supported.",
                {"headers_found": error.headers[:100]},
                code="unknown_format",
            )
        if isinstance(error, InvalidInventory):
            return Unprocessable(
                "The inventory document is not valid.",
                {"problems": error.messages},
                code="invalid_inventory",
            )
        return Unprocessable(str(error), code="invalid_file")

    def _load_billing(self, ingestion: Ingestion, upload: Upload) -> None:
        batch: list[dict] = []
        errors: list[dict] = []
        total = ingested = rejected = 0
        periods: dict[tuple[str, str], list[datetime]] = {}
        providers: set[str] = set()

        for result in parse_rows(ingestion.source_type, upload.rows):
            total += 1
            if isinstance(result, RowError):
                rejected += 1
                if len(errors) < MAX_ERROR_SAMPLES:
                    errors.append({"row": result.row, "reason": result.reason})
                continue
            ingested += 1
            batch.append(self._line_row(ingestion.id, result))
            providers.add(result.provider)
            period = periods.setdefault(
                (result.provider, result.account_id), [result.usage_start, result.usage_end]
            )
            period[0] = min(period[0], result.usage_start)
            period[1] = max(period[1], result.usage_end)
            if len(batch) >= BATCH_SIZE:
                self.session.execute(insert(CostLineItem), batch)
                batch = []
        if batch:
            self.session.execute(insert(CostLineItem), batch)

        self._finish(ingestion, total, ingested, rejected, errors)
        ingestion.provider = providers.pop() if len(providers) == 1 else None
        if periods:
            ingestion.period_start = min(p[0] for p in periods.values())
            ingestion.period_end = max(p[1] for p in periods.values())
        # The newest upload wins inside its period (design 7.5, R1.8).
        for (provider, account_id), (start, end) in periods.items():
            self.session.execute(
                delete(CostLineItem).where(
                    CostLineItem.ingestion_id != ingestion.id,
                    CostLineItem.provider == provider,
                    CostLineItem.account_id == account_id,
                    CostLineItem.usage_start >= start,
                    CostLineItem.usage_start < end,
                )
            )

    @staticmethod
    def _line_row(ingestion_id: int, item: LineRecord) -> dict:
        row = asdict(item)
        row["ingestion_id"] = ingestion_id
        return row

    def _load_inventory(self, ingestion: Ingestion, upload: Upload) -> None:
        assert upload.inventory is not None
        result = parse_inventory(upload.inventory)
        now = self.clock()
        ingestion.provider = result.provider
        errors = [{"row": e.row, "reason": e.reason} for e in result.errors[:MAX_ERROR_SAMPLES]]
        total = len(result.records) + len(result.errors)
        self._finish(ingestion, total, len(result.records), len(result.errors), errors)
        if not result.records:
            return  # rejected as no_valid_rows; an empty file must not mark everything gone

        # The file is a full snapshot of its account (R2.5). Rejected rows still name
        # resources that exist, so they are not marked gone.
        seen = upsert_resources(
            self.session,
            result.provider,
            result.account_id,
            result.records,
            source="upload",
            now=now,
            ingestion_id=ingestion.id,
        )
        mark_unseen_gone(
            self.session,
            result.provider,
            result.account_id,
            seen | result.rejected_keys,
            source="upload",
        )
        if result.collected_at:
            ingestion.period_start = ingestion.period_end = result.collected_at

    @staticmethod
    def _finish(
        ingestion: Ingestion, total: int, ingested: int, rejected: int, errors: list[dict]
    ) -> None:
        ingestion.rows_total = total
        ingestion.rows_ingested = ingested
        ingestion.rows_rejected = rejected
        ingestion.errors_sample = errors
        if ingested == 0:
            ingestion.status = "failed"
        elif rejected:
            ingestion.status = "completed_with_errors"
        else:
            ingestion.status = "completed"

    def _analyze(self, ingestion_id: int | None) -> int | None:
        """Run an analysis, waiting for a running one first. Returns the run ID, or None."""
        try:
            run = self.analysis.run(
                "ingestion", ingestion_id=ingestion_id, wait_seconds=ANALYSIS_WAIT_SECONDS
            )
        except AnalysisInProgress:
            logger.warning("analysis skipped: another run did not finish in time")
            return None
        return run.id
