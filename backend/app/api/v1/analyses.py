"""/api/v1/analyses: run an analysis now, and list past runs."""

from fastapi import APIRouter, status
from sqlalchemy import func, select

from app.api.deps import AnalysisDep, PagingDep, SessionDep
from app.models import AnalysisRun
from app.schemas import AnalysisRunOut, ErrorOut, Page

router = APIRouter(prefix="/analyses", tags=["analyses"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AnalysisRunOut,
    responses={409: {"model": ErrorOut}},
    summary="Run an analysis now",
)
def run_analysis(analysis: AnalysisDep) -> AnalysisRunOut:
    return AnalysisRunOut.model_validate(analysis.run("manual"))


@router.get("", response_model=Page[AnalysisRunOut], summary="List analysis runs, newest first")
def list_analyses(session: SessionDep, paging: PagingDep) -> Page[AnalysisRunOut]:
    total = session.scalar(select(func.count()).select_from(AnalysisRun)) or 0
    rows = session.scalars(
        select(AnalysisRun)
        .order_by(AnalysisRun.started_at.desc(), AnalysisRun.id.desc())
        .offset((paging.page - 1) * paging.page_size)
        .limit(paging.page_size)
    ).all()
    return Page[AnalysisRunOut](
        items=[AnalysisRunOut.model_validate(r) for r in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )
