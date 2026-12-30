"""Subtitle and FFmpeg compose request and response models."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

VisualStyle = Literal["documentary_motion", "tech_3d", "character_2d3d"]
ComposeStatus = Literal["queued", "running", "succeeded", "failed"]
QcStatus = Literal["pending", "passed", "failed"]
SubtitleStatus = Literal["ready", "failed"]


class SubtitleTrackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    production_job_id: UUID
    status: SubtitleStatus
    language: str
    cue_count: int
    asset_id: UUID | None
    body: str
    created_at: datetime
    updated_at: datetime


class VideoComposeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    production_job_id: UUID
    status: ComposeStatus
    visual_style: VisualStyle
    qc_status: QcStatus
    qc_report: str
    subtitle_track_id: UUID | None
    output_asset_id: UUID | None
    duration_ms: int | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class FilmAssembleResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    production_job_id: UUID
    subtitles: SubtitleTrackResponse
    compose: VideoComposeResponse
