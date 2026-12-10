"""/api/v1/remediation-plans: one bash script for several findings (R5.7)."""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.api.deps import ClockDep, SessionDep
from app.schemas import ErrorOut, PlanRequest
from app.services.findings import FindingService

router = APIRouter(tags=["remediation"])


@router.post(
    "/remediation-plans",
    response_class=PlainTextResponse,
    responses={
        200: {"content": {"text/x-shellscript": {"schema": {"type": "string"}}}},
        422: {"model": ErrorOut},
    },
    summary="Download a dry-run-by-default bash script for the selected findings",
)
def create_plan(body: PlanRequest, session: SessionDep, clock: ClockDep) -> PlainTextResponse:
    script = FindingService(session).plan(body.finding_ids, clock)
    return PlainTextResponse(
        script,
        media_type="text/x-shellscript",
        headers={"Content-Disposition": 'attachment; filename="remediation-plan.sh"'},
    )
