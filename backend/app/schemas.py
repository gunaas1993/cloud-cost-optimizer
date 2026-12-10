"""Pydantic request and response models (design section 10)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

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


class EvidenceOut(BaseModel):
    label: str
    value: str


class FindingOut(ORMModel):
    id: int
    fingerprint: str
    rule_id: str
    rule_title: str = ""
    category: str
    provider: str
    account_id: str
    region: str | None
    resource_id: str
    resource_type: str
    resource_name: str | None
    title: str
    status: str
    status_reason: str | None
    severity: str
    confidence: str
    monthly_cost: Money
    cost_source: str
    evidence: list[EvidenceOut]
    recommended_action: str
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None


class FindingPatch(BaseModel):
    status: Literal["acknowledged", "suppressed", "open"]
    reason: str | None = Field(default=None, max_length=1000)


class RuleOut(BaseModel):
    id: str
    provider: str
    resource_type: str
    title: str
    description: str
    category: str
    needs: str
    confidence: str
    recommended_action: str
    thresholds: dict[str, Any]
    enabled: bool
    open_findings: int


class BreakdownItem(BaseModel):
    key: str
    monthly_cost: Money
    count: int


class SummaryOut(BaseModel):
    currency: str = "USD"
    total_monthly_waste: Money
    annual_waste: Money
    open_findings: int
    resolved_findings: int
    realized_monthly_savings: Money
    by_category: list[BreakdownItem]
    by_provider: list[BreakdownItem]
    by_region: list[BreakdownItem]
    by_account: list[BreakdownItem]
    top_findings: list[FindingOut]
    last_analysis: AnalysisRunOut | None


class TrendPoint(BaseModel):
    date: date
    key: str
    cost: Money


class CostTrendOut(BaseModel):
    group_by: str
    points: list[TrendPoint]


class StepOut(BaseModel):
    order: int
    kind: Literal["precheck", "backup", "action", "verify"]
    description: str
    cli: str
    expect: str | None = None
    cli_dry_run: str | None = None
    sdk: str | None = None


class RemediationOut(BaseModel):
    finding_id: int
    rule_id: str
    risk: Literal["low", "medium", "high"]
    reversible: bool
    blocked: bool
    blocked_reason: str | None
    steps: list[StepOut]
    rollback: str | None
    notes: list[str]


class PlanRequest(BaseModel):
    finding_ids: list[int] = Field(min_length=1, max_length=500)


class MetaOut(BaseModel):
    version: str
    demo_mode: bool
    api_key_required: bool
    source_types: list[str]
    max_upload_mb: int
    scan_regions: list[str]


class ReadyOut(BaseModel):
    status: Literal["ready"]


class ScanRequest(BaseModel):
    regions: list[str] = Field(min_length=1, max_length=10, examples=[["eu-north-1"]])


class ScanOut(ORMModel):
    id: int
    provider: str
    account_id: str | None
    regions: list[str]
    status: Literal["queued", "running", "succeeded", "failed"]
    resources_found: int
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
