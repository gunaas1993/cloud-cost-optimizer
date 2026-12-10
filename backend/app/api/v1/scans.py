"""/api/v1/scans: start a read-only AWS scan and follow its status (R2.2, R2.6)."""

from fastapi import APIRouter, BackgroundTasks, status

from app.api.deps import PagingDep, ScanDep, SettingsDep
from app.errors import Unprocessable
from app.schemas import ErrorOut, Page, ScanOut, ScanRequest

router = APIRouter(prefix="/scans", tags=["scans"])


@router.post(
    "/aws",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ScanOut,
    responses={422: {"model": ErrorOut}},
    summary="Start a read-only scan of the given AWS regions",
    description=(
        "Returns at once with a queued scan. Poll GET /scans/{id} until the status is "
        "succeeded or failed. Regions must be listed in CCO_SCAN_REGIONS."
    ),
)
def start_scan(
    body: ScanRequest, scans: ScanDep, settings: SettingsDep, background: BackgroundTasks
) -> ScanOut:
    not_allowed = [r for r in body.regions if r not in settings.scan_regions]
    if not_allowed:
        raise Unprocessable(
            f"These regions are not enabled for scanning: {', '.join(not_allowed)}.",
            details={"allowed": settings.scan_regions, "rejected": not_allowed},
            code="region_not_allowed",
        )
    scan = scans.start(body.regions)
    background.add_task(scans.run, scan.id)
    return ScanOut.model_validate(scan)


@router.get("", response_model=Page[ScanOut], summary="List scans, newest first")
def list_scans(scans: ScanDep, paging: PagingDep) -> Page[ScanOut]:
    rows, total = scans.list_page(paging.page, paging.page_size)
    return Page[ScanOut](
        items=[ScanOut.model_validate(r) for r in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/{scan_id}",
    response_model=ScanOut,
    responses={404: {"model": ErrorOut}},
    summary="One scan's status, resource count, and error",
)
def get_scan(scan_id: int, scans: ScanDep) -> ScanOut:
    return ScanOut.model_validate(scans.get(scan_id))
