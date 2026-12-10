"""/api/v1/ingestions: upload, list, read, and delete billing exports and inventories."""

from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile, status

from app.api.deps import AnalysisDep, ClockDep, PagingDep, SessionDep, SettingsDep
from app.ingest.detect import SOURCE_TYPES
from app.models import Ingestion
from app.schemas import ErrorOut, IngestionOut, Page
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/ingestions", tags=["ingestions"])

ERRORS = {409: {"model": ErrorOut}, 413: {"model": ErrorOut}, 422: {"model": ErrorOut}}


def _service(session, analysis, clock, settings) -> IngestionService:
    return IngestionService(session, analysis, clock, settings.max_upload_mb)


def _out(ingestion: Ingestion, run_id: int | None) -> IngestionOut:
    out = IngestionOut.model_validate(ingestion)
    out.analysis_run_id = run_id
    return out


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=IngestionOut,
    responses=ERRORS,
    summary="Upload a billing export or an inventory file",
    description=(
        "Multipart upload. The format is detected from the header row or JSON keys unless "
        f"`source_type` is given ({', '.join(SOURCE_TYPES)}). `force=true` replaces an "
        "earlier upload of the same file. An analysis runs after a successful upload."
    ),
)
def create_ingestion(
    session: SessionDep,
    analysis: AnalysisDep,
    clock: ClockDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="CSV, JSON, or gzip-compressed file")],
    source_type: Annotated[str | None, Form()] = None,
    force: Annotated[bool, Form()] = False,
) -> IngestionOut:
    service = _service(session, analysis, clock, settings)
    ingestion = service.ingest(file.file, file.filename or "upload", source_type or None, force)
    return _out(ingestion, service.latest_run_ids([ingestion.id]).get(ingestion.id))


@router.get("", response_model=Page[IngestionOut], summary="List ingestions, newest first")
def list_ingestions(
    session: SessionDep,
    analysis: AnalysisDep,
    clock: ClockDep,
    settings: SettingsDep,
    paging: PagingDep,
) -> Page[IngestionOut]:
    service = _service(session, analysis, clock, settings)
    items, total = service.list_page(paging.page, paging.page_size)
    runs = service.latest_run_ids([i.id for i in items])
    return Page[IngestionOut](
        items=[_out(i, runs.get(i.id)) for i in items],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/{ingestion_id}",
    response_model=IngestionOut,
    responses={404: {"model": ErrorOut}},
    summary="Get one ingestion",
)
def get_ingestion(
    ingestion_id: int,
    session: SessionDep,
    analysis: AnalysisDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> IngestionOut:
    service = _service(session, analysis, clock, settings)
    ingestion = service.get(ingestion_id)
    return _out(ingestion, service.latest_run_ids([ingestion.id]).get(ingestion.id))


@router.delete(
    "/{ingestion_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorOut}},
    summary="Delete an ingestion with its rows, then re-run analysis",
)
def delete_ingestion(
    ingestion_id: int,
    session: SessionDep,
    analysis: AnalysisDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> Response:
    _service(session, analysis, clock, settings).delete(ingestion_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
