"""Ingestion of billing exports and inventories (design section 7.5)."""

import hashlib
import logging
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.errors import Conflict, NotFound, PayloadTooLarge, Unprocessable
from app.ingest.detect import SOURCE_TYPES, UnknownFormat, detect
from app.ingest.inventory import InvalidInventory, parse_inventory
from app.ingest.parsers import InvalidFile, RowError, Upload, open_upload, parse_rows
from app.ingest.records import CostLineItem as LineRecord
from app.models import AnalysisRun, CostLineItem, Ingestion, Resource
from app.services.analysis import AnalysisInProgress, AnalysisService

logger = logging.getLogger("cco.ingestion")

BATCH_SIZE = 1000
MAX_ERROR_SAMPLES = 50
CHUNK = 1024 * 1024


class IngestionService:
    def __init__(
        self,
        session: Session,
        analysis: AnalysisService,
        clock: Callable[[], datetime],
        max_upload_mb: int,
    ) -> None:
        self.session = session
        self.analysis = analysis
        self.clock = clock
        self.max_bytes = max_upload_mb * 1024 * 1024

    # ------------------------------------------------------------------ public API

    def ingest(
        self,
        stream: BinaryIO,
        filename: str,
        source_type: str | None = None,
        force: bool = False,
        auto_analyze: bool = True,
    ) -> Ingestion:
        if source_type is not None and source_type not in SOURCE_TYPES:
            raise Unprocessable(
                f"source_type must be one of {', '.join(SOURCE_TYPES)}.", code="invalid_source_type"
            )
        with tempfile.TemporaryDirectory(prefix="cco-upload-") as workdir:
            path = Path(workdir) / "upload"
            sha256 = self._save(stream, path)
            ingestion = self._ingest_file(path, filename, sha256, source_type, force)
        if auto_analyze:
            self._analyze(ingestion.id)
        return ingestion

    def delete(self, ingestion_id: int) -> None:
        ingestion = self.session.get(Ingestion, ingestion_id)
        if ingestion is None:
            raise NotFound(f"Ingestion {ingestion_id} does not exist.")
        self.session.delete(ingestion)
        self.session.commit()
        self._analyze(None)

    def get(self, ingestion_id: int) -> Ingestion:
        ingestion = self.session.get(Ingestion, ingestion_id)
        if ingestion is None:
            raise NotFound(f"Ingestion {ingestion_id} does not exist.")
        return ingestion

    def list_page(self, page: int, page_size: int) -> tuple[list[Ingestion], int]:
        total = self.session.scalar(select(func.count()).select_from(Ingestion)) or 0
        items = self.session.scalars(
            select(Ingestion)
            .order_by(Ingestion.created_at.desc(), Ingestion.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return list(items), total

    def latest_run_ids(self, ingestion_ids: list[int]) -> dict[int, int]:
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
                        f"The file is larger than {self.max_bytes // (1024 * 1024)} MB.",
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
            with open_upload(path) as upload:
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
        except Exception:
            session.rollback()
            raise

        if ingestion.rows_ingested == 0 and ingestion.rows_total > 0:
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
                raise UnknownFormat(upload.headers)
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
        if total > 0 and not result.records:
            return

        existing = {
            r.resource_key: r
            for r in self.session.scalars(
                select(Resource).where(
                    Resource.provider == result.provider,
                    Resource.account_id == result.account_id,
                )
            )
        }
        seen: set[str] = set()
        for record in result.records:
            if record.resource_key in seen:
                continue  # the first record wins when a file repeats a resource
            seen.add(record.resource_key)
            values = asdict(record)
            row = existing.get(record.resource_key)
            if row is None:
                row = Resource(first_seen_at=now, **values)
                self.session.add(row)
            else:
                for name, value in values.items():
                    setattr(row, name, value)
            row.source = "upload"
            row.ingestion_id = ingestion.id
            row.scan_id = None
            row.last_seen_at = now
            row.gone = False
        # The file is a full snapshot of its account (R2.5).
        self.session.flush()
        self.session.execute(
            update(Resource)
            .where(
                Resource.provider == result.provider,
                Resource.account_id == result.account_id,
                Resource.source == "upload",
                Resource.gone.is_(False),
                Resource.resource_key.not_in(seen) if seen else Resource.id.is_not(None),
            )
            .values(gone=True)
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
        if total > 0 and ingested == 0:
            ingestion.status = "failed"
        elif rejected:
            ingestion.status = "completed_with_errors"
        else:
            ingestion.status = "completed"

    def _analyze(self, ingestion_id: int | None) -> int | None:
        try:
            run = self.analysis.run("ingestion", ingestion_id=ingestion_id)
        except AnalysisInProgress:
            logger.warning("analysis skipped: another run is in progress")
            return None
        return run.id
