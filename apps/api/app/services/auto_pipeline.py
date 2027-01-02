"""Fully automatic production: approved topic -> script -> images -> voice
-> composed vertical video -> Douyin/Xiaohongshu publish packages.

Runs in a daemon thread; progress and estimated API cost are persisted on
AutoPipelineRun so the cockpit can show real state and failures bubble up
in the owner's inbox. Adapters are injectable for tests (no paid calls).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_engine
from app.models import (
    ArtifactVersion,
    Asset,
    ContentIdea,
    Project,
    ShotBreakdown,
    VideoProductionJob,
    VideoTask,
)
from app.models.ops import AutoPipelineRun
from app.services.ai_adapter import complete_chat_with_usage
from app.services.assets import get_storage_root
from app.services.image_adapter import download_image, generate_image
from app.services.ops import build_publish_package
from app.services.video_composition import CompositionShot, compose_video
from app.services.voice_adapter import synthesize_speech

logger = logging.getLogger(__name__)

STAGE_PROGRESS = {
    "queued": 0, "script": 10, "image": 35, "voice": 60,
    "compose": 80, "package": 95, "done": 100, "failed": 100,
}
STAGE_LABEL = {
    "queued": "排队中", "script": "阿剧写脚本分镜", "image": "画画生成画面",
    "voice": "画画配音", "compose": "阿剪合成成片", "package": "小发打包双平台版本",
    "done": "已完成，等你确认发布", "failed": "失败",
}

_SYSTEM = (
    "你是短视频编剧，为抖音/小红书双平台写 30-45 秒竖屏口播脚本。"
    "只输出 JSON，不要解释：{\"title\":\"≤20字标题\",\"caption\":\"发布文案\","
    "\"topics\":\"#话题1 #话题2\",\"shots\":[{\"narration\":\"口播句\","
    "\"image_prompt\":\"英文生图提示词，竖屏构图\"}]}。"
    "shots 4-6 个，每句口播 15-35 字，钩子开头，不卖课不夸大。"
)


@dataclass
class PipelineDeps:
    """Injectable adapters; defaults call the real paid providers."""

    chat: object = None
    image: object = None
    download: object = None
    voice: object = None
    compose: object = None
    settings: Settings | None = None
    storage_root: Path | None = None

    def resolve(self) -> "PipelineDeps":
        return PipelineDeps(
            chat=self.chat or complete_chat_with_usage,
            image=self.image or generate_image,
            download=self.download or download_image,
            voice=self.voice or synthesize_speech,
            compose=self.compose or compose_video,
            settings=self.settings or get_settings(),
            storage_root=self.storage_root or get_storage_root(),
        )


@dataclass
class _Script:
    title: str
    caption: str
    topics: str
    shots: list[dict] = field(default_factory=list)


def parse_script(raw: str, fallback_title: str) -> _Script:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[4:] if text.lower().startswith("json") else text
    try:
        data = json.loads(text)
        shots = [
            {"narration": str(s["narration"]).strip(),
             "image_prompt": str(s.get("image_prompt") or s["narration"]).strip()}
            for s in data["shots"] if str(s.get("narration", "")).strip()
        ][:6]
        if not shots:
            raise ValueError("no shots")
        return _Script(
            title=(str(data.get("title") or fallback_title).strip()[:20]
                   or fallback_title[:20]),
            caption=str(data.get("caption") or "").strip(),
            topics=str(data.get("topics") or "#AI工具 #自媒体运营").strip(),
            shots=shots,
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        lines = [ln.strip(" -#") for ln in text.splitlines() if ln.strip()][:6]
        if not lines:
            lines = [fallback_title]
        return _Script(
            title=fallback_title[:20], caption=fallback_title,
            topics="#AI工具 #自媒体运营",
            shots=[{"narration": ln, "image_prompt": ln} for ln in lines],
        )


def _set(session: Session, run: AutoPipelineRun, stage: str, detail: str = "") -> None:
    run.stage = stage
    run.progress = STAGE_PROGRESS[stage]
    run.detail = detail or STAGE_LABEL[stage]
    if stage not in ("done", "failed"):
        run.status = "running"
    session.commit()


def _recost(session: Session, run: AutoPipelineRun, settings: Settings) -> None:
    run.cost_ai_cny = round(
        run.ai_input_tokens / 1_000_000 * settings.cost_ai_input_cny_per_1m
        + run.ai_output_tokens / 1_000_000 * settings.cost_ai_output_cny_per_1m, 4)
    run.cost_image_cny = round(run.image_count * settings.cost_image_cny_per_image, 4)
    run.cost_tts_cny = round(
        run.tts_chars / 10_000 * settings.cost_tts_cny_per_10k_chars, 4)
    run.cost_total_cny = round(
        run.cost_ai_cny + run.cost_image_cny + run.cost_tts_cny, 4)
    session.commit()


def create_run(session: Session, workspace_id: UUID, idea: ContentIdea) -> AutoPipelineRun:
    run = AutoPipelineRun(
        workspace_id=workspace_id, project_id=idea.project_id,
        content_idea_id=idea.id, title=idea.title[:120],
        status="queued", stage="queued", progress=0, detail=STAGE_LABEL["queued"],
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def start_run_async(run_id: UUID) -> None:
    thread = threading.Thread(
        target=_run_in_thread, args=(run_id,),
        name=f"auto-pipeline-{run_id}", daemon=True,
    )
    thread.start()


def _run_in_thread(run_id: UUID) -> None:
    with Session(get_engine()) as session:
        run_pipeline(session, run_id)


def run_pipeline(session: Session, run_id: UUID,
                 deps: PipelineDeps | None = None) -> AutoPipelineRun | None:
    deps = (deps or PipelineDeps()).resolve()
    settings = deps.settings
    run = session.get(AutoPipelineRun, run_id)
    if run is None:
        return None
    idea = session.get(ContentIdea, run.content_idea_id)
    try:
        # 1) 脚本分镜（DeepSeek）
        _set(session, run, "script")
        result = deps.chat(
            settings, system=_SYSTEM,
            user=f"选题：{idea.title}\n简介：{idea.brief or '（无）'}",
        )
        run.ai_input_tokens += result.input_tokens
        run.ai_output_tokens += result.output_tokens
        _recost(session, run, settings)
        script = parse_script(result.text, idea.title)
        run.title = script.title
        session.commit()

        workdir = deps.storage_root / "auto-pipeline" / run.id.hex
        workdir.mkdir(parents=True, exist_ok=True)

        # 2) 生图（Seedream）
        _set(session, run, "image", f"画画生成画面 0/{len(script.shots)}")
        image_paths: list[Path] = []
        for index, shot in enumerate(script.shots):
            generated = deps.image(settings, prompt=shot["image_prompt"])
            payload = generated.payload or deps.download(generated.url)
            path = workdir / f"shot-{index}.jpg"
            path.write_bytes(payload)
            image_paths.append(path)
            run.image_count += 1
            _recost(session, run, settings)
            _set(session, run, "image",
                 f"画画生成画面 {index + 1}/{len(script.shots)}")

        # 3) 配音（seed-tts-2.0）
        _set(session, run, "voice", f"画画配音 0/{len(script.shots)}")
        audio_paths: list[Path] = []
        for index, shot in enumerate(script.shots):
            audio = deps.voice(settings, text=shot["narration"])
            path = workdir / f"shot-{index}.mp3"
            path.write_bytes(audio)
            audio_paths.append(path)
            run.tts_chars += len(shot["narration"])
            _recost(session, run, settings)
            _set(session, run, "voice",
                 f"画画配音 {index + 1}/{len(script.shots)}")

        # 4) 合成竖屏成片（FFmpeg）
        _set(session, run, "compose")
        output = workdir / "final.mp4"
        composed = deps.compose(
            [CompositionShot(image_path=img, narration=shot["narration"],
                             audio_path=aud)
             for img, aud, shot in zip(image_paths, audio_paths, script.shots)],
            output,
        )

        # 5) 落库 + 双平台发布包
        _set(session, run, "package")
        job = _persist_job(session, run, idea, script, output, composed)
        run.video_production_job_id = job.id
        session.commit()
        for platform in ("douyin", "xiaohongshu"):
            build_publish_package(
                session, run.workspace_id, job.id, platform=platform,
                caption=script.caption, topics=script.topics,
                cover_text=script.title,
            )
        run.status = "succeeded"
        _set(session, run, "done")
        run.status = "succeeded"
        session.commit()
    except Exception as exc:  # noqa: BLE001 - failure must bubble to inbox
        logger.exception("auto pipeline %s failed", run_id)
        session.rollback()
        run = session.get(AutoPipelineRun, run_id)
        if run is not None:
            run.status = "failed"
            run.stage = "failed"
            run.progress = 100
            run.error = f"{type(exc).__name__}: {exc}"[:500]
            run.detail = "生产失败，点重试或检查接口配置"
            session.commit()
    return run


def _persist_job(session: Session, run: AutoPipelineRun, idea: ContentIdea,
                 script: _Script, output: Path, composed) -> VideoProductionJob:
    now = datetime.now(timezone.utc)
    task = VideoTask(
        workspace_id=run.workspace_id, project_id=run.project_id,
        title=script.title, assignee_role="media", status="succeeded",
        status_changed_at=now,
    )
    session.add(task)
    session.flush()
    body = "\n".join(s["narration"] for s in script.shots)
    artifact = ArtifactVersion(
        workspace_id=run.workspace_id, project_id=run.project_id,
        content_idea_id=idea.id, artifact_type="script",
        artifact_key=f"auto-script-{run.id.hex[:8]}", version=1,
        title=f"{script.title} 脚本", content_format="markdown", body=body,
        content_sha256=hashlib.sha256(body.encode()).hexdigest(),
        status="accepted",
    )
    session.add(artifact)
    session.flush()
    breakdown = ShotBreakdown(
        workspace_id=run.workspace_id, project_id=run.project_id,
        content_idea_id=idea.id, script_artifact_id=artifact.id,
        status="ready", shot_count=len(script.shots),
    )
    session.add(breakdown)
    session.flush()
    root = get_storage_root()
    try:
        rel = str(output.resolve().relative_to(root.resolve()))
    except ValueError:
        rel = f"auto-pipeline/{run.id.hex}/final.mp4"
    asset = Asset(
        workspace_id=run.workspace_id, project_id=run.project_id,
        video_task_id=task.id, content_idea_id=idea.id, kind="video",
        logical_name=f"auto-final-{run.id.hex[:8]}", version=1,
        storage_path=rel, byte_size=output.stat().st_size, format="mp4",
        origin="ffmpeg", status="active", mime_type="video/mp4",
        duration_ms=int(getattr(composed, "duration_seconds", 0) * 1000) or None,
        checksum_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
    )
    session.add(asset)
    session.flush()
    job = VideoProductionJob(
        workspace_id=run.workspace_id, project_id=run.project_id,
        content_idea_id=idea.id, video_task_id=task.id,
        script_artifact_id=artifact.id, breakdown_id=breakdown.id,
        title=script.title, status="done",
        shot_count=len(script.shots), required_shot_count=len(script.shots),
        accepted_shot_count=len(script.shots), composed_asset_id=asset.id,
        composed_duration_ms=asset.duration_ms, composed_at=now,
    )
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def list_runs(session: Session, workspace_id: UUID, limit: int = 20) -> list[dict]:
    rows = list(session.scalars(
        select(AutoPipelineRun)
        .where(AutoPipelineRun.workspace_id == workspace_id)
        .order_by(AutoPipelineRun.created_at.desc()).limit(limit)
    ))
    return [present_run(r) for r in rows]


def present_run(run: AutoPipelineRun) -> dict:
    return {
        "id": str(run.id), "title": run.title, "status": run.status,
        "stage": run.stage, "progress": run.progress, "detail": run.detail,
        "error": run.error,
        "job_id": str(run.video_production_job_id) if run.video_production_job_id else None,
        "cost": {
            "ai_input_tokens": run.ai_input_tokens,
            "ai_output_tokens": run.ai_output_tokens,
            "image_count": run.image_count,
            "tts_chars": run.tts_chars,
            "ai_cny": run.cost_ai_cny,
            "image_cny": run.cost_image_cny,
            "tts_cny": run.cost_tts_cny,
            "total_cny": run.cost_total_cny,
            "estimated": True,
        },
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


def month_cost_cny(session: Session, workspace_id: UUID) -> float:
    from sqlalchemy import func

    now = datetime.now(timezone.utc)
    total = session.scalar(
        select(func.coalesce(func.sum(AutoPipelineRun.cost_total_cny), 0)).where(
            AutoPipelineRun.workspace_id == workspace_id,
            func.extract("year", AutoPipelineRun.created_at) == now.year,
            func.extract("month", AutoPipelineRun.created_at) == now.month,
        )
    )
    return round(float(total or 0), 4)
