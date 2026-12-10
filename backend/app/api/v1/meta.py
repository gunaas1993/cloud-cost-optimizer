"""/api/v1/meta and /api/v1/demo/seed (R8.3)."""

from pathlib import Path

from fastapi import APIRouter, status

from app import __version__
from app.api.deps import AnalysisDep, ClockDep, SessionDep, SettingsDep
from app.demo import seed
from app.errors import NotFound
from app.ingest.detect import SOURCE_TYPES
from app.schemas import AnalysisRunOut, ErrorOut, MetaOut

router = APIRouter(tags=["meta"])


@router.get(
    "/meta",
    response_model=MetaOut,
    summary="Version, supported source types, demo mode, and limits",
)
def get_meta(settings: SettingsDep) -> MetaOut:
    return MetaOut(
        version=__version__,
        demo_mode=settings.demo_mode,
        api_key_required=bool(settings.api_key.get_secret_value()),
        source_types=list(SOURCE_TYPES),
        max_upload_mb=settings.max_upload_mb,
        scan_regions=settings.scan_regions,
    )


@router.post(
    "/demo/seed",
    status_code=status.HTTP_201_CREATED,
    response_model=AnalysisRunOut,
    responses={404: {"model": ErrorOut}, 409: {"model": ErrorOut}},
    summary="Load the bundled sample files and run an analysis (demo mode only)",
    description="Returns 404 unless CCO_DEMO_MODE is true. Running it again replaces the samples.",
)
def seed_demo(
    session: SessionDep, settings: SettingsDep, analysis: AnalysisDep, clock: ClockDep
) -> AnalysisRunOut:
    if not settings.demo_mode:
        raise NotFound("Demo mode is off. Set CCO_DEMO_MODE=true to load the sample data.")
    run = seed(session, analysis, clock, Path(settings.samples_dir), settings.max_upload_mb)
    return AnalysisRunOut.model_validate(run)
