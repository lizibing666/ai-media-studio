from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TrendCandidateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    source: str
    title: str
    url: str | None
    heat: int
    matched_keywords: str
    score: float
    status: str
    fetched_at: datetime


class TrendFetchRequest(BaseModel):
    source: Literal["sample", "weibo", "dailyhot"] = "dailyhot"
    keywords: list[str] | None = None
    only_matched: bool = False


class TrendFetchResponse(BaseModel):
    created: int
    updated: int
    skipped: int
    total: int
    source: str


class MetricCreate(BaseModel):
    platform: Literal["douyin", "xiaohongshu"]
    metric_date: date
    content_title: str = ""
    views: int = Field(default=0, ge=0)
    likes: int = Field(default=0, ge=0)
    comments: int = Field(default=0, ge=0)
    shares: int = Field(default=0, ge=0)
    followers_gained: int = 0
    source: Literal["manual", "import", "adapter"] = "manual"


class MetricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    platform: str
    metric_date: date
    content_title: str
    views: int
    likes: int
    comments: int
    shares: int
    followers_gained: int
    source: str


class MetricImportRequest(BaseModel):
    csv_text: str


class PublishPackageCreate(BaseModel):
    platform: Literal["douyin", "xiaohongshu", "both"] = "both"
    caption: str = ""
    topics: str = ""
    cover_text: str = ""


class PublishPackageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    video_production_job_id: UUID
    platform: str
    title: str
    caption: str
    topics: str
    cover_text: str
    ai_declaration: str
    byte_size: int
    published_at: datetime | None = None
    created_at: datetime
