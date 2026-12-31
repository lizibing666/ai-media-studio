"""Generate subtitles and compose a local film from accepted shots."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Asset, ScriptShot, SubtitleTrack, VideoComposeJob, VideoProductionJob
from app.schemas.film_production import (
    FilmAssembleResponse,
    SubtitleTrackResponse,
    VideoComposeResponse,
)
from app.services.asset_files import resolve_asset_file, write_image_file
from app.services.assets import create_rendered_asset, get_storage_root
from app.services.video_production import (
    VideoProductionCancelledError,
    VideoProductionNotFoundError,
    present_job,
)
from app.services.voice_generation import list_job_voiceovers
from app.services.workflow_locks import lock_content_idea, lock_project, workflow_write
from app.core.config import Settings

_LOCK_TIMEOUT = "55P03"
_STYLE_KEYWORDS = (
    ("tech_3d", ("科技", "数据", "三维", "3d", "芯片", "电路", "界面")),
    ("character_2d3d", ("角色", "人物", "动画", "卡通", "二次元")),
)


class FilmMaterialsIncompleteError(Exception):
    code = "film_materials_incomplete"


class FilmVoiceIncompleteError(Exception):
    code = "film_voice_incomplete"


class FilmComposeFailedError(Exception):
    code = "film_compose_failed"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail)
        self.detail = detail


class FilmQcFailedError(Exception):
    code = "film_qc_failed"


class SubtitleTrackNotFoundError(Exception):
    code = "subtitle_track_not_found"


class VideoComposeNotFoundError(Exception):
    code = "video_compose_not_found"


class FilmLockTimeoutError(Exception):
    code = "lock_timeout"


def _sqlstate(exc: BaseException) -> str | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        origin = getattr(current, "orig", None)
        if isinstance(origin, BaseException):
            state = getattr(origin, "sqlstate", None)
            if isinstance(state, str):
                return state
            current = origin
            continue
        state = getattr(current, "sqlstate", None)
        if isinstance(state, str):
            return state
        current = current.__cause__ or current.__context__
    return None


def _write(session: Session, action):
    try:
        with workflow_write(session):
            return action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise FilmLockTimeoutError from exc
        raise


def _require_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    writable: bool = True,
) -> VideoProductionJob:
    job = session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.id == job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise VideoProductionNotFoundError
    if writable and job.status == "cancelled":
        raise VideoProductionCancelledError
    return job


def _lock_writable_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
) -> VideoProductionJob:
    job = _require_job(session, workspace_id, job_id)
    lock_project(session, workspace_id, job.project_id)
    lock_content_idea(session, workspace_id, job.project_id, job.content_idea_id)
    return _require_job(session, workspace_id, job_id)


def _guard_writable_job(session: Session, workspace_id: UUID, job_id: UUID) -> VideoProductionJob:
    job = _write(session, lambda: _lock_writable_job(session, workspace_id, job_id))
    session.commit()
    return job


def _shots(session: Session, job: VideoProductionJob) -> list[ScriptShot]:
    return list(
        session.scalars(
            select(ScriptShot)
            .where(ScriptShot.breakdown_id == job.breakdown_id)
            .order_by(ScriptShot.sequence_no.asc())
        ).all()
    )


def choose_visual_style(shots: list[ScriptShot]) -> str:
    text = " ".join(
        f"{shot.visual_description} {shot.scene_description} {shot.image_prompt}" for shot in shots
    ).lower()
    for style, keywords in _STYLE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return style
    return "documentary_motion"


def _srt_timestamp(total_ms: int) -> str:
    hours, rem = divmod(max(total_ms, 0), 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def build_srt(cues: list[tuple[int, int, str]]) -> str:
    blocks = []
    for index, (start_ms, end_ms, text) in enumerate(cues, start=1):
        blocks.append(f"{index}\n{_srt_timestamp(start_ms)} --> {_srt_timestamp(end_ms)}\n{text.strip()}\n")
    return "\n".join(blocks).strip() + "\n"


def _probe_duration_ms(path: Path) -> int:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise FilmComposeFailedError
    try:
        seconds = float(result.stdout.strip())
    except ValueError as exc:
        raise FilmComposeFailedError from exc
    return max(int(round(seconds * 1000)), 1)


def _run(command: list[str], *, cwd: Path | None = None) -> None:
    result = subprocess.run(command, check=False, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        raise FilmComposeFailedError(result.stderr[-2000:] if result.stderr else "ffmpeg failed")


def _style_filter(style: str, frames: int) -> str:
    if style == "tech_3d":
        zoom = "zoom+0.0018"
    elif style == "character_2d3d":
        zoom = "zoom+0.0006"
    else:
        zoom = "zoom+0.0012"
    return (
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
        f"zoompan=z='min({zoom},1.08)':d={frames}:s=1280x720:fps=25,"
        "format=yuv420p"
    )


def _present_subtitles(track: SubtitleTrack) -> SubtitleTrackResponse:
    return SubtitleTrackResponse(
        id=track.id,
        production_job_id=track.production_job_id,
        status=track.status,  # type: ignore[arg-type]
        language=track.language,
        cue_count=track.cue_count,
        asset_id=track.asset_id,
        body=track.body,
        created_at=track.created_at,
        updated_at=track.updated_at,
    )


def _present_compose(job: VideoComposeJob) -> VideoComposeResponse:
    return VideoComposeResponse(
        id=job.id,
        production_job_id=job.production_job_id,
        status=job.status,  # type: ignore[arg-type]
        visual_style=job.visual_style,  # type: ignore[arg-type]
        qc_status=job.qc_status,  # type: ignore[arg-type]
        qc_report=job.qc_report,
        subtitle_track_id=job.subtitle_track_id,
        output_asset_id=job.output_asset_id,
        duration_ms=job.duration_ms,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def get_subtitle_track(session: Session, workspace_id: UUID, job_id: UUID) -> SubtitleTrackResponse:
    _require_job(session, workspace_id, job_id, writable=False)
    track = session.scalar(
        select(SubtitleTrack).where(
            SubtitleTrack.production_job_id == job_id,
            SubtitleTrack.workspace_id == workspace_id,
        )
    )
    if track is None:
        raise SubtitleTrackNotFoundError
    return _present_subtitles(track)


def get_compose_job(session: Session, workspace_id: UUID, job_id: UUID) -> VideoComposeResponse:
    _require_job(session, workspace_id, job_id, writable=False)
    compose = session.scalar(
        select(VideoComposeJob).where(
            VideoComposeJob.production_job_id == job_id,
            VideoComposeJob.workspace_id == workspace_id,
        )
    )
    if compose is None:
        raise VideoComposeNotFoundError
    return _present_compose(compose)


def generate_subtitles(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    settings: Settings,
) -> SubtitleTrackResponse:
    job = _guard_writable_job(session, workspace_id, job_id)
    existing = session.scalar(
        select(SubtitleTrack).where(SubtitleTrack.production_job_id == job.id)
    )
    if existing is not None and existing.status == "ready":
        return _present_subtitles(existing)
    voice = list_job_voiceovers(session, workspace_id, job_id, settings=settings)
    shots = _shots(session, job)
    voice_by_shot = {item.shot_id: item for item in voice.shots}
    cues: list[tuple[int, int, str]] = []
    cursor = 0
    for shot in shots:
        duration_ms = shot.duration_seconds * 1000
        item = voice_by_shot.get(shot.id)
        if item and item.asset_id is not None:
            asset = session.get(Asset, item.asset_id)
            if asset is not None:
                audio_path = resolve_asset_file(asset.storage_path, asset.workspace_id, asset.project_id)
                duration_ms = max(duration_ms, _probe_duration_ms(audio_path))
        cues.append((cursor, cursor + duration_ms, shot.narration))
        cursor += duration_ms
    body = build_srt(cues)
    payload = body.encode("utf-8")
    asset_id = uuid4()
    relative = f"projects/{job.workspace_id}/{job.project_id}/{asset_id}.srt"
    write_image_file(get_storage_root(), relative, job.workspace_id, job.project_id, payload)

    def _action() -> SubtitleTrack:
        locked = _lock_writable_job(session, workspace_id, job.id)
        create_rendered_asset(
            session,
            workspace_id,
            job.project_id,
            asset_id=asset_id,
            kind="project_file",
            origin="generate",
            logical_name=f"subtitles-{job.id}",
            storage_path=relative,
            byte_size=len(payload),
            file_format="srt",
            mime_type="application/x-subrip",
            checksum_sha256=hashlib.sha256(payload).hexdigest(),
            duration_ms=cursor,
            content_idea_id=job.content_idea_id,
            video_task_id=locked.video_task_id,
        )
        track = existing or SubtitleTrack(
            workspace_id=locked.workspace_id,
            project_id=locked.project_id,
            content_idea_id=locked.content_idea_id,
            production_job_id=locked.id,
            language="zh-CN",
            cue_count=len(cues),
            body=body,
            status="ready",
            asset_id=asset_id,
        )
        track.asset_id = asset_id
        track.cue_count = len(cues)
        track.body = body
        track.status = "ready"
        session.add(track)
        session.flush()
        return track

    track = _write(session, _action)
    session.commit()
    session.refresh(track)
    return _present_subtitles(track)


def _qc_film(path: Path, subtitle_path: Path) -> tuple[str, int]:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0:
        raise FilmQcFailedError
    payload = json.loads(probe.stdout or "{}")
    streams = payload.get("streams") or []
    kinds = {item.get("codec_type") for item in streams}
    duration_ms = _probe_duration_ms(path)
    problems = []
    if "video" not in kinds:
        problems.append("missing_video_stream")
    if "audio" not in kinds:
        problems.append("missing_audio_stream")
    if duration_ms < 50:
        problems.append("duration_too_short")
    if path.stat().st_size <= 0:
        problems.append("empty_file")
    if not subtitle_path.is_file() or subtitle_path.stat().st_size <= 0:
        problems.append("missing_subtitles")
    report = {
        "passed": not problems,
        "problems": problems,
        "duration_ms": duration_ms,
        "byte_size": path.stat().st_size,
        "streams": sorted(kind for kind in kinds if kind),
    }
    if problems:
        raise FilmQcFailedError
    return json.dumps(report, ensure_ascii=False), duration_ms


def compose_film(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    settings: Settings,
) -> VideoComposeResponse:
    job = _guard_writable_job(session, workspace_id, job_id)
    existing = session.scalar(
        select(VideoComposeJob).where(VideoComposeJob.production_job_id == job.id)
    )
    if existing is not None and existing.status == "succeeded" and existing.qc_status == "passed":
        return _present_compose(existing)
    presented = present_job(session, job)
    if presented.status != "ready":
        raise FilmMaterialsIncompleteError
    shots = _shots(session, job)
    voice = list_job_voiceovers(session, workspace_id, job_id, settings=settings)
    voice_by_shot = {item.shot_id: item for item in voice.shots}
    shots_by_id = {shot.id: shot for shot in shots}
    materials: list[tuple[ScriptShot, Path, Path, int]] = []
    for shot_view in presented.shots:
        shot = shots_by_id.get(shot_view.id)
        if shot is None:
            raise FilmMaterialsIncompleteError
        if shot_view.required and shot_view.accepted_asset_id is None:
            raise FilmMaterialsIncompleteError
        image_asset = session.get(Asset, shot_view.accepted_asset_id) if shot_view.accepted_asset_id else None
        voice_item = voice_by_shot.get(shot.id)
        if image_asset is None or voice_item is None or voice_item.asset_id is None:
            raise FilmVoiceIncompleteError
        audio_asset = session.get(Asset, voice_item.asset_id)
        if audio_asset is None:
            raise FilmVoiceIncompleteError
        image_path = resolve_asset_file(image_asset.storage_path, image_asset.workspace_id, image_asset.project_id)
        audio_path = resolve_asset_file(audio_asset.storage_path, audio_asset.workspace_id, audio_asset.project_id)
        duration_ms = max(shot.duration_seconds * 1000, _probe_duration_ms(audio_path))
        materials.append((shot, image_path, audio_path, duration_ms))
    if not materials:
        raise FilmMaterialsIncompleteError
    subtitles = generate_subtitles(session, workspace_id, job_id, settings=settings)
    subtitle_asset = session.get(Asset, subtitles.asset_id) if subtitles.asset_id else None
    if subtitle_asset is None:
        raise FilmComposeFailedError
    subtitle_path = resolve_asset_file(
        subtitle_asset.storage_path, subtitle_asset.workspace_id, subtitle_asset.project_id
    )
    style = choose_visual_style(shots)
    work = Path(tempfile.mkdtemp(prefix="film-compose-"))
    try:
        clip_paths: list[Path] = []
        for index, (_shot, image_path, audio_path, duration_ms) in enumerate(materials, start=1):
            clip = work / f"shot-{index:03d}.mp4"
            frames = max(int(round(duration_ms / 40)), 1)
            seconds = f"{duration_ms / 1000:.3f}"
            _run(
                [
                    "ffmpeg",
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(image_path),
                    "-i",
                    str(audio_path),
                    "-vf",
                    _style_filter(style, frames),
                    "-af",
                    "apad",
                    "-t",
                    seconds,
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    str(clip),
                ]
            )
            clip_paths.append(clip)
        concat_list = work / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{path.as_posix()}'\n" for path in clip_paths),
            encoding="utf-8",
        )
        joined = work / "joined.mp4"
        _run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(joined),
            ]
        )
        local_srt = work / "film.srt"
        local_srt.write_text(subtitles.body, encoding="utf-8")
        output = work / "film.mp4"
        burned = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(joined),
                "-vf",
                f"subtitles={local_srt.name}",
                "-c:a",
                "copy",
                str(output),
            ],
            check=False,
            capture_output=True,
            text=True,
            cwd=work,
        )
        if burned.returncode != 0:
            _run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(joined),
                    "-i",
                    str(local_srt),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "copy",
                    "-c:s",
                    "mov_text",
                    str(output),
                ]
            )
        qc_report, duration_ms = _qc_film(output, local_srt)
        payload = output.read_bytes()
    except FilmComposeFailedError:
        raise
    except FilmQcFailedError:
        raise
    except Exception as exc:
        raise FilmComposeFailedError from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)

    asset_id = uuid4()
    relative = f"videos/{job.workspace_id}/{job.project_id}/{asset_id}.mp4"
    write_image_file(get_storage_root(), relative, job.workspace_id, job.project_id, payload)

    def _action() -> VideoComposeJob:
        locked = _lock_writable_job(session, workspace_id, job.id)
        create_rendered_asset(
            session,
            workspace_id,
            locked.project_id,
            asset_id=asset_id,
            kind="video",
            origin="ffmpeg",
            logical_name=f"film-{job.id}",
            storage_path=relative,
            byte_size=len(payload),
            file_format="mp4",
            mime_type="video/mp4",
            checksum_sha256=hashlib.sha256(payload).hexdigest(),
            duration_ms=duration_ms,
            content_idea_id=locked.content_idea_id,
            video_task_id=locked.video_task_id,
        )
        compose = existing or VideoComposeJob(
            workspace_id=locked.workspace_id,
            project_id=locked.project_id,
            content_idea_id=locked.content_idea_id,
            production_job_id=locked.id,
            visual_style=style,
            status="succeeded",
            qc_status="passed",
            qc_report=qc_report,
        )
        compose.subtitle_track_id = subtitles.id
        compose.output_asset_id = asset_id
        compose.status = "succeeded"
        compose.visual_style = style
        compose.qc_status = "passed"
        compose.qc_report = qc_report
        compose.duration_ms = duration_ms
        compose.error_code = None
        compose.error_message = None
        session.add(compose)
        session.flush()
        return compose

    compose = _write(session, _action)
    session.commit()
    session.refresh(compose)
    return _present_compose(compose)


def assemble_film(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    settings: Settings,
) -> FilmAssembleResponse:
    subtitles = generate_subtitles(session, workspace_id, job_id, settings=settings)
    compose = compose_film(session, workspace_id, job_id, settings=settings)
    return FilmAssembleResponse(production_job_id=job_id, subtitles=subtitles, compose=compose)
