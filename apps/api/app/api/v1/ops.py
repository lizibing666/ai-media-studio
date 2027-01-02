"""Operations routes: trend radar, overview, metrics, publish packages."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Workspace
from app.schemas.ops import (
    MetricCreate,
    MetricImportRequest,
    MetricResponse,
    PublishPackageCreate,
    PublishPackageResponse,
    TrendCandidateResponse,
    TrendFetchRequest,
    TrendFetchResponse,
)
from app.services.ops import (
    PublishPackageError,
    build_publish_package,
    import_metrics_csv,
    list_metrics,
    decide_idea,
    list_packages,
    mark_published,
    ops_overview,
    pending_for_owner,
    package_file,
    upsert_metric,
)
from app.services.auto_pipeline import create_run, list_runs, start_run_async
from app.services.metrics_adapter import adapter_statuses
from app.services.trends import (
    TrendSourceError,
    build_source,
    ingest_trends,
    list_candidates,
    set_candidate_status,
)

router = APIRouter(tags=["ops"])


@router.get("/ops/overview")
def overview(session: Session = Depends(get_db),
             workspace: Workspace = Depends(get_local_workspace)) -> dict:
    return ops_overview(session, workspace.id)


@router.post("/ops/trends/fetch", response_model=TrendFetchResponse)
def fetch_trends(payload: TrendFetchRequest,
                 session: Session = Depends(get_db),
                 workspace: Workspace = Depends(get_local_workspace)) -> TrendFetchResponse:
    settings = get_settings()
    try:
        source = build_source(payload.source, settings.trend_dailyhot_base_url)
        items = source.fetch()
    except TrendSourceError as exc:
        raise HTTPException(status_code=502, detail={
            "code": "trend_source_failed", "message": str(exc)}) from None
    result = ingest_trends(session, workspace.id, items, payload.keywords,
                           only_matched=payload.only_matched)
    return TrendFetchResponse(**result, source=payload.source)


@router.get("/ops/trends", response_model=list[TrendCandidateResponse])
def trends(status: Literal["pending", "approved", "rejected"] = "pending",
           limit: int = Query(default=50, ge=1, le=200),
           session: Session = Depends(get_db),
           workspace: Workspace = Depends(get_local_workspace)):
    return list_candidates(session, workspace.id, status, limit)


@router.post("/ops/trends/{candidate_id}/approve",
             response_model=TrendCandidateResponse)
def approve_trend(candidate_id: UUID, session: Session = Depends(get_db),
                  workspace: Workspace = Depends(get_local_workspace)):
    row = set_candidate_status(session, workspace.id, candidate_id, "approved")
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "trend_not_found", "message": "Trend candidate not found."})
    _start_pipeline_for_trend(session, workspace.id, row)
    return row


@router.post("/ops/trends/{candidate_id}/reject",
             response_model=TrendCandidateResponse)
def reject_trend(candidate_id: UUID, session: Session = Depends(get_db),
                 workspace: Workspace = Depends(get_local_workspace)):
    row = set_candidate_status(session, workspace.id, candidate_id, "rejected")
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "trend_not_found", "message": "Trend candidate not found."})
    return row


@router.get("/ops/metrics/adapters")
def metrics_adapters() -> list[dict]:
    return adapter_statuses()


@router.post("/ops/metrics", response_model=MetricResponse, status_code=201)
def create_metric(payload: MetricCreate, session: Session = Depends(get_db),
                  workspace: Workspace = Depends(get_local_workspace)):
    return upsert_metric(session, workspace.id, payload.model_dump())


@router.post("/ops/metrics/import")
def import_metrics(payload: MetricImportRequest,
                   session: Session = Depends(get_db),
                   workspace: Workspace = Depends(get_local_workspace)) -> dict:
    return import_metrics_csv(session, workspace.id, payload.csv_text)


@router.get("/ops/metrics", response_model=list[MetricResponse])
def metrics(platform: Literal["douyin", "xiaohongshu"] | None = None,
            limit: int = Query(default=100, ge=1, le=500),
            session: Session = Depends(get_db),
            workspace: Workspace = Depends(get_local_workspace)):
    return list_metrics(session, workspace.id, platform, limit)


@router.post("/ops/video-productions/{job_id}/publish-package",
             response_model=PublishPackageResponse, status_code=201)
def create_package(job_id: UUID, payload: PublishPackageCreate,
                   session: Session = Depends(get_db),
                   workspace: Workspace = Depends(get_local_workspace)):
    try:
        return build_publish_package(
            session, workspace.id, job_id, platform=payload.platform,
            caption=payload.caption, topics=payload.topics,
            cover_text=payload.cover_text)
    except PublishPackageError as exc:
        code = str(exc)
        status = 404 if code == "production_not_found" else 409
        if code.startswith("xiaohongshu_title_too_long"):
            message = f"小红书标题超限（当前 {code.rsplit(':', 1)[-1]} 字，需 ≤20 字），先改标题。"
        elif code == "ai_declaration_missing":
            message = "AI 声明缺失，不能生成发布包。"
        else:
            message = "Publish package cannot be built yet."
        raise HTTPException(status_code=status, detail={
            "code": code, "message": message}) from None


@router.get("/ops/publish-packages", response_model=list[PublishPackageResponse])
def packages(session: Session = Depends(get_db),
             workspace: Workspace = Depends(get_local_workspace)):
    return list_packages(session, workspace.id)


@router.get("/ops/publish-packages/{package_id}/download")
def download_package(package_id: UUID, session: Session = Depends(get_db),
                     workspace: Workspace = Depends(get_local_workspace)):
    found = package_file(session, workspace.id, package_id)
    if found is None:
        raise HTTPException(status_code=404, detail={
            "code": "package_not_found", "message": "Publish package not found."})
    package, path = found
    return FileResponse(path, media_type="application/zip",
                        filename=f"{package.title}-发布包.zip")


@router.get("/ops/pending")
def pending(session: Session = Depends(get_db),
            workspace: Workspace = Depends(get_local_workspace)) -> dict:
    return pending_for_owner(session, workspace.id)


@router.post("/ops/ideas/{idea_id}/approve")
def approve_idea(idea_id: UUID, session: Session = Depends(get_db),
                 workspace: Workspace = Depends(get_local_workspace)) -> dict:
    row = decide_idea(session, workspace.id, idea_id, True)
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "idea_not_found", "message": "Idea not found."})
    run = create_run(session, workspace.id, row)
    start_run_async(run.id)
    return {"id": str(row.id), "status": row.status, "run_id": str(run.id)}


@router.post("/ops/ideas/{idea_id}/reject")
def reject_idea(idea_id: UUID, session: Session = Depends(get_db),
                workspace: Workspace = Depends(get_local_workspace)) -> dict:
    row = decide_idea(session, workspace.id, idea_id, False)
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "idea_not_found", "message": "Idea not found."})
    return {"id": str(row.id), "status": row.status}


@router.post("/ops/publish-packages/{package_id}/mark-published",
             response_model=PublishPackageResponse)
def mark_package_published(package_id: UUID,
                           session: Session = Depends(get_db),
                           workspace: Workspace = Depends(get_local_workspace)):
    row = mark_published(session, workspace.id, package_id)
    if row is None:
        raise HTTPException(status_code=404, detail={
            "code": "package_not_found", "message": "Publish package not found."})
    return row


def _start_pipeline_for_trend(session, workspace_id, candidate) -> None:
    """Approved trend becomes an active idea in the first project, then runs."""
    from sqlalchemy import select as _select

    from app.models import ContentIdea, Project

    project = session.scalar(
        _select(Project).where(
            Project.workspace_id == workspace_id,
            Project.status != "archived",
        ).order_by(Project.created_at)
    )
    if project is None:
        return
    idea = ContentIdea(
        workspace_id=workspace_id, project_id=project.id,
        title=candidate.title[:120],
        brief=f"热点来源 {candidate.source}，关键词 {candidate.matched_keywords}",
        status="active",
    )
    session.add(idea)
    session.commit()
    session.refresh(idea)
    run = create_run(session, workspace_id, idea)
    start_run_async(run.id)


@router.get("/ops/pipeline-runs")
def pipeline_runs(session: Session = Depends(get_db),
                  workspace: Workspace = Depends(get_local_workspace)) -> list[dict]:
    return list_runs(session, workspace.id)


@router.post("/ops/pipeline-runs/{run_id}/retry")
def retry_pipeline_run(run_id: UUID, session: Session = Depends(get_db),
                       workspace: Workspace = Depends(get_local_workspace)) -> dict:
    from app.models.ops import AutoPipelineRun

    old = session.get(AutoPipelineRun, run_id)
    if old is None or old.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail={
            "code": "run_not_found", "message": "Pipeline run not found."})
    from app.models import ContentIdea

    idea = session.get(ContentIdea, old.content_idea_id)
    run = create_run(session, workspace.id, idea)
    start_run_async(run.id)
    return {"run_id": str(run.id), "status": run.status}
