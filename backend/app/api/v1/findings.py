"""/api/v1/findings: query, read, and triage findings."""

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import PagingDep, SessionDep
from app.schemas import ErrorOut, FindingOut, FindingPatch, Page, RemediationOut
from app.services.findings import SORT_COLUMNS, FindingService, to_out

router = APIRouter(prefix="/findings", tags=["findings"])

Status = Literal["open", "acknowledged", "suppressed", "resolved"]


@router.get(
    "",
    response_model=Page[FindingOut],
    responses={422: {"model": ErrorOut}},
    summary="List findings with filters, sort, and paging",
)
def list_findings(
    session: SessionDep,
    paging: PagingDep,
    provider: Literal["aws", "azure"] | None = None,
    rule_id: str | None = None,
    status: Annotated[list[Status] | None, Query()] = None,
    region: str | None = None,
    account_id: str | None = None,
    min_cost: Annotated[Decimal | None, Query(ge=0)] = None,
    q: Annotated[
        str | None, Query(max_length=200, description="Resource ID or name contains")
    ] = None,
    sort: Annotated[
        str,
        Query(description=f"One of {', '.join(sorted(SORT_COLUMNS))}; prefix '-' for descending"),
    ] = "-monthly_cost",
) -> Page[FindingOut]:
    rows, total = FindingService(session).query(
        provider=provider,
        rule_id=rule_id,
        status=list(status) if status else None,
        region=region,
        account_id=account_id,
        min_cost=min_cost,
        q=q,
        sort=sort,
        page=paging.page,
        page_size=paging.page_size,
    )
    return Page[FindingOut](
        items=[to_out(f) for f in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/{finding_id}",
    response_model=FindingOut,
    responses={404: {"model": ErrorOut}},
    summary="Get one finding",
)
def get_finding(finding_id: int, session: SessionDep) -> FindingOut:
    return to_out(FindingService(session).get(finding_id))


@router.patch(
    "/{finding_id}",
    response_model=FindingOut,
    responses={404: {"model": ErrorOut}, 422: {"model": ErrorOut}},
    summary="Acknowledge, suppress (reason required), or reopen a finding",
)
def patch_finding(finding_id: int, body: FindingPatch, session: SessionDep) -> FindingOut:
    return to_out(FindingService(session).set_status(finding_id, body.status, body.reason))


@router.get(
    "/{finding_id}/remediation",
    response_model=RemediationOut,
    responses={404: {"model": ErrorOut}},
    summary="Remediation steps for a finding: precheck, backup, action, verify",
    description="Generated on each request from the finding. Never stored and never run.",
)
def get_remediation(finding_id: int, session: SessionDep) -> RemediationOut:
    return FindingService(session).get_remediation(finding_id)
