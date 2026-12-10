"""Pydantic request and response models (design section 10)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# Money values are JSON strings with two decimals, so no float rounding reaches clients.
Money = Annotated[
    Decimal,
    PlainSerializer(lambda v: f"{Decimal(v):.2f}", return_type=str, when_used="always"),
    Field(json_schema_extra={"type": "string", "pattern": r"^-?\d+\.\d{2}$"}),
]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


class RowErrorOut(BaseModel):
    row: int
    reason: str


class IngestionOut(ORMModel):
    id: int
    filename: str
    source_type: str
    provider: str | None
    status: str
    rows_total: int
    rows_ingested: int
    rows_rejected: int
    errors_sample: list[RowErrorOut]
    period_start: datetime | None
    period_end: datetime | None
    sha256: str
    created_at: datetime
    analysis_run_id: int | None = None


class AnalysisRunOut(ORMModel):
    id: int
    trigger: str
    ingestion_id: int | None
    scan_id: int | None
    status: str
    error: str | None
    findings_new: int
    findings_resolved: int
    findings_open: int
    total_monthly_waste: Money
    realized_monthly_savings: Money
    started_at: datetime
    finished_at: datetime | None


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorOut(BaseModel):
    error: ErrorBody
