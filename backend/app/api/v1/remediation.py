"""/api/v1/remediation-plans: one bash script for several findings (R5.7)."""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.api.deps import ClockDep, FindingDep
from app.schemas import PlanRequest

router = APIRouter(tags=["remediation"])

# The success body is a script, so errors must name their JSON media type themselves.
JSON_ERROR = {
    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorOut"}}}
}


@router.post(
    "/remediation-plans",
    response_class=PlainTextResponse,
    responses={
        200: {"content": {"text/x-shellscript": {"schema": {"type": "string"}}}},
        401: JSON_ERROR,
        422: JSON_ERROR,
    },
    summary="Download a dry-run-by-default bash script for the selected findings",
)
def create_plan(body: PlanRequest, findings: FindingDep, clock: ClockDep) -> PlainTextResponse:
    script = findings.plan(body.finding_ids, clock)
    return PlainTextResponse(
        script,
        media_type="text/x-shellscript",
        headers={"Content-Disposition": 'attachment; filename="remediation-plan.sh"'},
    )
