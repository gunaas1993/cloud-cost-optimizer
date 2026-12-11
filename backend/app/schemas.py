"""Pydantic request and response models (design section 10)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from app.ingest.records import Provider
from app.pricing import money
from app.rules.base import Category, Confidence, CostSource, Needs, Severity

FindingStatus = Literal["open", "acknowledged", "suppressed", "resolved"]
IngestionStatus = Literal["pending", "completed", "completed_with_errors", "failed"]
RunStatus = Literal["running", "succeeded", "failed"]
Trigger = Literal["manual", "ingestion", "scan", "demo"]

# Money values are JSON strings with two decimals, so no float rounding reaches clients.
# They round half up, like every other money value (design 8.4).
Money = Annotated[
    Decimal,
    PlainSerializer(lambda v: f"{money(Decimal(v))}", return_type=str, when_used="always"),
    Field(json_schema_extra={"type": "string", "pattern": r"^-?\d+\.\d{2}$"}),
]


class ORMModel(BaseModel):
    """Base for responses read straight from database rows."""

    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    """One page of a list, with the total number of items."""

    items: list[T]
    total: int
    page: int
    page_size: int


class RowErrorOut(BaseModel):
    """A rejected row: its line number and the reason."""

    row: int
    reason: str


class IngestionOut(ORMModel):
    """An uploaded file: format, row counts, error samples, and period covered."""

    id: int
    filename: str
    source_type: str
    provider: Provider | None
    status: IngestionStatus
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
    """One analysis run: what triggered it and how findings and waste changed."""

    id: int
    trigger: Trigger
    ingestion_id: int | None
    scan_id: int | None
    status: RunStatus
    error: str | None
    findings_new: int
    findings_resolved: int
    findings_open: int
    total_monthly_waste: Money
    realized_monthly_savings: Money
    started_at: datetime
    finished_at: datetime | None


class ErrorBody(BaseModel):
    """The fields of an error: a stable code, a message for people, and details."""

    code: str
    message: str
    details: Any = None


class ErrorOut(BaseModel):
    """The error envelope every failed request returns (R6.2)."""

    error: ErrorBody


class EvidenceOut(BaseModel):
    """One fact that supports a finding, as a label and a value."""

    label: str
    value: str


class FindingOut(ORMModel):
    """A waste finding: the resource, its monthly cost, evidence, and status."""

    id: int
    fingerprint: str
    rule_id: str
    rule_title: str = ""
    category: Category
    provider: Provider
    account_id: str
    region: str | None
    resource_id: str
    resource_type: str
    resource_name: str | None
    title: str
    status: FindingStatus
    status_reason: str | None
    severity: Severity
    confidence: Confidence
    monthly_cost: Money
    cost_source: CostSource
    evidence: list[EvidenceOut]
    recommended_action: str
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None


class FindingPatch(BaseModel):
    """A status change. Suppressing needs a reason."""

    status: Literal["acknowledged", "suppressed", "open"]
    reason: str | None = Field(default=None, max_length=1000)


class RuleOut(BaseModel):
    """A detection rule with the thresholds in effect and its open findings."""

    id: str
    provider: Provider
    resource_type: str
    title: str
    description: str
    category: Category
    needs: Needs
    confidence: Confidence
    recommended_action: str
    thresholds: dict[str, Any]
    enabled: bool
    open_findings: int


class BreakdownItem(BaseModel):
    """Open waste for one category, provider, region, or account."""

    key: str
    monthly_cost: Money
    count: int


class SummaryOut(BaseModel):
    """Overview KPIs, waste breakdowns, and the costliest open findings."""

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
    """Billed usage cost for one day and one service."""

    date: date
    key: str
    cost: Money


class CostTrendOut(BaseModel):
    """Daily billed usage cost, grouped by service."""

    group_by: str
    points: list[TrendPoint]


class StepOut(BaseModel):
    """One remediation step: a command with its dry run and SDK equivalent."""

    order: int
    kind: Literal["precheck", "backup", "action", "verify"]
    description: str
    cli: str
    expect: str | None = None
    cli_dry_run: str | None = None
    sdk: str | None = None


class RemediationOut(BaseModel):
    """Remediation for a finding: steps, risk, reversibility, and rollback."""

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
    """The findings to put in one remediation script."""

    finding_ids: list[int] = Field(min_length=1, max_length=500)


class MetaOut(BaseModel):
    """Server facts the dashboard reads at startup."""

    version: str
    demo_mode: bool
    api_key_required: bool
    source_types: list[str]
    max_upload_mb: int
    scan_regions: list[str]


class ReadyOut(BaseModel):
    """The readiness check result."""

    status: Literal["ready"]


class ScanRequest(BaseModel):
    """The AWS regions to scan."""

    regions: list[str] = Field(min_length=1, max_length=10, examples=[["eu-north-1"]])


class ScanOut(ORMModel):
    """A live AWS scan: its status, resource count, and error."""

    id: int
    provider: Literal["aws"]
    account_id: str | None
    regions: list[str]
    status: Literal["queued", "running", "succeeded", "failed"]
    resources_found: int
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
