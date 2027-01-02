"""Operations overview, platform metrics and publish-package bundling."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Asset, ContentIdea, Project, VideoProductionJob
from app.models.ops import AutoPipelineRun, PlatformMetric, PublishPackage, TrendCandidate
from app.services.assets import get_storage_root

EMPLOYEES = [
    {"name": "雷达", "role": "选题情报", "floor": 1, "stage": "trends"},
    {"name": "守门", "role": "权限审核", "floor": 1, "stage": "review"},
    {"name": "阿剧", "role": "脚本编辑", "floor": 2, "stage": "script"},
    {"name": "妙妙", "role": "文案分镜", "floor": 2, "stage": "script"},
    {"name": "画画", "role": "画面配音", "floor": 3, "stage": "production"},
    {"name": "阿剪", "role": "剪辑字幕", "floor": 3, "stage": "production"},
    {"name": "挑刺", "role": "质检合规", "floor": 3, "stage": "review"},
    {"name": "阿衡", "role": "调度", "floor": 4, "stage": "dispatch"},
    {"name": "小发", "role": "发布互动", "floor": 4, "stage": "publish"},
    {"name": "数数", "role": "数据复盘", "floor": 4, "stage": "metrics"},
]

PIPELINE = [
    {"key": "trends", "label": "热点雷达"},
    {"key": "ideas", "label": "选题审批"},
    {"key": "script", "label": "脚本分镜"},
    {"key": "production", "label": "画面配音"},
    {"key": "compose", "label": "成片合成"},
    {"key": "review", "label": "质检审核"},
    {"key": "package", "label": "发布包"},
    {"key": "publish", "label": "平台发布"},
    {"key": "metrics", "label": "数据复盘"},
]

AI_DECLARATION = "本内容由 AI 辅助生成，发布时请在平台勾选 AI 生成内容声明。"


def _count(session: Session, model, workspace_id: UUID, **filters) -> int:
    stmt = select(func.count()).select_from(model).where(
        model.workspace_id == workspace_id
    )
    for key, value in filters.items():
        stmt = stmt.where(getattr(model, key) == value)
    return int(session.scalar(stmt) or 0)


def _metric_totals(session: Session, workspace_id: UUID, platform: str) -> dict:
    row = session.execute(
        select(
            func.coalesce(func.sum(PlatformMetric.views), 0),
            func.coalesce(func.sum(PlatformMetric.likes), 0),
            func.coalesce(func.sum(PlatformMetric.comments), 0),
            func.coalesce(func.sum(PlatformMetric.shares), 0),
            func.coalesce(func.sum(PlatformMetric.followers_gained), 0),
            func.count(),
            func.max(PlatformMetric.metric_date),
        ).where(
            PlatformMetric.workspace_id == workspace_id,
            PlatformMetric.platform == platform,
        )
    ).one()
    return {
        "platform": platform,
        "views": int(row[0]), "likes": int(row[1]), "comments": int(row[2]),
        "shares": int(row[3]), "followers_gained": int(row[4]),
        "records": int(row[5]),
        "latest_date": row[6].isoformat() if row[6] else None,
        "data_source": "manual/import" if row[5] else "none",
    }


def ops_overview(session: Session, workspace_id: UUID) -> dict:
    counts = {
        "projects": _count(session, Project, workspace_id),
        "ideas_pending": _count(session, ContentIdea, workspace_id, status="draft"),
        "ideas_active": _count(session, ContentIdea, workspace_id, status="active"),
        "trends_pending": _count(session, TrendCandidate, workspace_id, status="pending"),
        "productions_done": _count(session, VideoProductionJob, workspace_id, status="done"),
        "productions_active": int(session.scalar(
            select(func.count()).select_from(VideoProductionJob).where(
                VideoProductionJob.workspace_id == workspace_id,
                VideoProductionJob.status.in_(("ready", "composing", "blocked")),
            )
        ) or 0),
        "packages": _count(session, PublishPackage, workspace_id),
        "assets": _count(session, Asset, workspace_id, status="active"),
    }
    run_stage = {}
    for stage, n in session.execute(
        select(AutoPipelineRun.stage, func.count()).where(
            AutoPipelineRun.workspace_id == workspace_id,
            AutoPipelineRun.status.in_(("queued", "running")),
        ).group_by(AutoPipelineRun.stage)
    ):
        run_stage[stage] = int(n)
    stage_counts = {
        "trends": counts["trends_pending"],
        "ideas": counts["ideas_pending"],
        "script": run_stage.get("script", 0) + run_stage.get("queued", 0),
        "production": run_stage.get("image", 0) + run_stage.get("voice", 0),
        "compose": run_stage.get("compose", 0) + run_stage.get("package", 0),
        "review": counts["ideas_pending"],
        "package": counts["packages"],
        "publish": counts["packages"],
        "metrics": int(session.scalar(
            select(func.count()).select_from(PlatformMetric).where(
                PlatformMetric.workspace_id == workspace_id
            )
        ) or 0),
    }
    employees = []
    for emp in EMPLOYEES:
        busy = stage_counts.get(emp["stage"], 0) > 0
        employees.append({**emp, "status": "working" if busy else "idle",
                          "queue": stage_counts.get(emp["stage"], 0)})
    from app.services.auto_pipeline import list_runs, month_cost_cny

    return {
        "counts": counts,
        "month_cost_cny": month_cost_cny(session, workspace_id),
        "pipeline_runs": list_runs(session, workspace_id, limit=5),
        "employees": employees,
        "pipeline": [{**node, "count": stage_counts.get(node["key"], 0)}
                     for node in PIPELINE],
        "platforms": [
            _metric_totals(session, workspace_id, "douyin"),
            _metric_totals(session, workspace_id, "xiaohongshu"),
        ],
        "note": "生产数据为本地实时统计；平台数据来自手动录入/导入，无自动同步时不显示虚构数字。",
    }


def upsert_metric(session: Session, workspace_id: UUID, data: dict) -> PlatformMetric:
    row = session.scalar(
        select(PlatformMetric).where(
            PlatformMetric.workspace_id == workspace_id,
            PlatformMetric.platform == data["platform"],
            PlatformMetric.metric_date == data["metric_date"],
            PlatformMetric.content_title == data.get("content_title", ""),
        )
    )
    if row is None:
        row = PlatformMetric(workspace_id=workspace_id, **data)
        session.add(row)
    else:
        for key, value in data.items():
            setattr(row, key, value)
    session.commit()
    session.refresh(row)
    return row


def import_metrics_csv(session: Session, workspace_id: UUID, text: str) -> dict:
    """CSV columns: platform,metric_date,content_title,views,likes,comments,shares,followers_gained"""
    reader = csv.DictReader(io.StringIO(text))
    imported = skipped = 0
    for raw in reader:
        try:
            data = {
                "platform": (raw.get("platform") or "").strip(),
                "metric_date": date.fromisoformat((raw.get("metric_date") or "").strip()),
                "content_title": (raw.get("content_title") or "").strip(),
                "views": int(raw.get("views") or 0),
                "likes": int(raw.get("likes") or 0),
                "comments": int(raw.get("comments") or 0),
                "shares": int(raw.get("shares") or 0),
                "followers_gained": int(raw.get("followers_gained") or 0),
                "source": "import",
            }
            if data["platform"] not in ("douyin", "xiaohongshu"):
                raise ValueError("platform")
        except (ValueError, TypeError):
            skipped += 1
            continue
        upsert_metric(session, workspace_id, data)
        imported += 1
    return {"imported": imported, "skipped": skipped}


def list_metrics(session: Session, workspace_id: UUID,
                 platform: str | None = None, limit: int = 100) -> list[PlatformMetric]:
    stmt = select(PlatformMetric).where(PlatformMetric.workspace_id == workspace_id)
    if platform:
        stmt = stmt.where(PlatformMetric.platform == platform)
    return list(session.scalars(
        stmt.order_by(PlatformMetric.metric_date.desc()).limit(limit)
    ))


class PublishPackageError(Exception):
    pass


def build_publish_package(
    session: Session, workspace_id: UUID, job_id: UUID,
    *, platform: str = "both", caption: str = "", topics: str = "",
    cover_text: str = "",
) -> PublishPackage:
    job = session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.id == job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise PublishPackageError("production_not_found")
    if job.status != "done" or job.composed_asset_id is None:
        raise PublishPackageError("composition_not_ready")
    video = session.scalar(
        select(Asset).where(Asset.id == job.composed_asset_id,
                            Asset.workspace_id == workspace_id)
    )
    idea = session.scalar(
        select(ContentIdea).where(ContentIdea.id == job.content_idea_id,
                                  ContentIdea.workspace_id == workspace_id)
    )
    cover = session.scalar(
        select(Asset).where(
            Asset.workspace_id == workspace_id,
            Asset.project_id == job.project_id,
            Asset.kind == "cover",
            Asset.status == "active",
        ).order_by(Asset.created_at.desc())
    )
    title = job.title
    # 发布前置校验（学 FanPost）：含小红书时标题 ≤20 字，不过不生成发布包。
    if platform in ("both", "xiaohongshu") and len(title) > 20:
        raise PublishPackageError(
            f"xiaohongshu_title_too_long:{len(title)}")
    if not AI_DECLARATION.strip():
        raise PublishPackageError("ai_declaration_missing")
    caption = caption or (idea.brief if idea and idea.brief else title)
    topics = topics or "#AI工具 #自媒体运营 #AI员工"
    cover_text = cover_text or title[:20]
    root = get_storage_root()
    rel = f"publish-packages/{uuid4().hex}.zip"
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    checklist = (
        f"# 发布清单\n\n- 平台：{platform}\n- 标题：{title}\n"
        f"- 封面大字：{cover_text}\n- 文案：{caption}\n- 话题：{topics}\n"
        f"- AI声明：{AI_DECLARATION}\n\n"
        "发布步骤：上传成片 → 设置封面 → 粘贴标题文案话题 → 勾选 AI 生成声明 → 确认发布。\n"
    )
    meta = {"title": title, "caption": caption, "topics": topics,
            "cover_text": cover_text, "platform": platform,
            "ai_declaration": AI_DECLARATION, "job_id": str(job.id)}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("发布清单.md", checklist)
        bundle.writestr("文案.txt", f"{title}\n\n{caption}\n\n{topics}\n")
        bundle.writestr("meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        if video is not None:
            video_path = root / video.storage_path
            if video_path.is_file():
                bundle.write(video_path, "成片.mp4")
        if cover is not None:
            cover_path = root / cover.storage_path
            if cover_path.is_file():
                bundle.write(cover_path, f"封面{Path(cover.storage_path).suffix or '.png'}")
    package = PublishPackage(
        workspace_id=workspace_id, project_id=job.project_id,
        video_production_job_id=job.id, platform=platform, title=title,
        caption=caption, topics=topics, cover_text=cover_text,
        ai_declaration=AI_DECLARATION, storage_path=rel,
        byte_size=target.stat().st_size,
    )
    session.add(package)
    session.commit()
    session.refresh(package)
    return package


def list_packages(session: Session, workspace_id: UUID,
                  limit: int = 50) -> list[PublishPackage]:
    return list(session.scalars(
        select(PublishPackage)
        .where(PublishPackage.workspace_id == workspace_id)
        .order_by(PublishPackage.created_at.desc()).limit(limit)
    ))


def package_file(session: Session, workspace_id: UUID,
                 package_id: UUID) -> tuple[PublishPackage, Path] | None:
    package = session.scalar(
        select(PublishPackage).where(
            PublishPackage.id == package_id,
            PublishPackage.workspace_id == workspace_id,
        )
    )
    if package is None:
        return None
    path = get_storage_root() / package.storage_path
    if not path.is_file():
        return None
    return package, path


def pending_for_owner(session: Session, workspace_id: UUID) -> dict:
    """Only two things need the owner: topic approval and publish confirmation."""
    trends = list(session.scalars(
        select(TrendCandidate).where(
            TrendCandidate.workspace_id == workspace_id,
            TrendCandidate.status == "pending",
        ).order_by(TrendCandidate.score.desc()).limit(20)
    ))
    ideas = list(session.scalars(
        select(ContentIdea).where(
            ContentIdea.workspace_id == workspace_id,
            ContentIdea.status == "draft",
        ).order_by(ContentIdea.created_at.desc()).limit(20)
    ))
    packaged_job_ids = select(PublishPackage.video_production_job_id).where(
        PublishPackage.workspace_id == workspace_id,
        PublishPackage.published_at.is_(None),
    )
    done_jobs = list(session.scalars(
        select(VideoProductionJob).where(
            VideoProductionJob.workspace_id == workspace_id,
            VideoProductionJob.status == "done",
        ).order_by(VideoProductionJob.created_at.desc()).limit(20)
    ))
    packages = list(session.scalars(
        select(PublishPackage).where(
            PublishPackage.workspace_id == workspace_id,
            PublishPackage.published_at.is_(None),
        ).order_by(PublishPackage.created_at.desc()).limit(20)
    ))
    packaged = {str(p.video_production_job_id) for p in packages}
    from app.services.auto_pipeline import list_runs

    runs = list_runs(session, workspace_id, limit=10)
    cost_by_job = {r["job_id"]: r["cost"] for r in runs if r["job_id"]}
    return {
        "runs": runs,
        "failures": [r for r in runs if r["status"] == "failed"],
        "topics": [
            {"kind": "trend", "id": str(t.id), "title": t.title,
             "detail": f"{t.source} · 热度 {t.heat} · {t.matched_keywords}",
             "score": t.score}
            for t in trends
        ] + [
            {"kind": "idea", "id": str(i.id), "title": i.title,
             "detail": (i.brief or "草稿选题")[:120], "score": None}
            for i in ideas
        ],
        "publish": [
            {"kind": "package", "id": str(p.id), "job_id": str(p.video_production_job_id),
             "title": p.title, "platform": p.platform, "has_package": True,
             "byte_size": p.byte_size,
             "cost": cost_by_job.get(str(p.video_production_job_id))}
            for p in packages
        ] + [
            {"kind": "job", "id": str(j.id), "job_id": str(j.id),
             "title": j.title, "platform": "both", "has_package": False,
             "byte_size": 0}
            for j in done_jobs if str(j.id) not in packaged
            and not session.scalar(
                select(func.count()).select_from(PublishPackage).where(
                    PublishPackage.video_production_job_id == j.id,
                    PublishPackage.published_at.is_not(None),
                )
            )
        ],
    }


def decide_idea(session: Session, workspace_id: UUID, idea_id: UUID,
                approve: bool) -> ContentIdea | None:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        return None
    idea.status = "active" if approve else "archived"
    session.commit()
    session.refresh(idea)
    return idea


def mark_published(session: Session, workspace_id: UUID,
                   package_id: UUID) -> PublishPackage | None:
    from datetime import datetime, timezone

    package = session.scalar(
        select(PublishPackage).where(
            PublishPackage.id == package_id,
            PublishPackage.workspace_id == workspace_id,
        )
    )
    if package is None:
        return None
    package.published_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(package)
    return package
