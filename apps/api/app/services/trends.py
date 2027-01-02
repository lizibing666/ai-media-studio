"""Trend radar: pluggable public hot-list sources, no logged-in scraping.

Sources implement ``fetch() -> list[TrendItem]``. Built-ins:
- ``dailyhot``: DailyHotApi-compatible JSON (self-hosted or public instance),
  base URL from TREND_DAILYHOT_BASE_URL.
- ``weibo``: Weibo public hot-search JSON endpoint (no login).
- ``sample``: offline sample data, clearly labelled, for local verification.
"""

from __future__ import annotations

import json
import math
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ops import TrendCandidate

DEFAULT_KEYWORDS = [
    "AI工具", "ChatGPT", "DeepSeek", "即梦", "可灵", "剪映", "抖音运营",
    "小红书运营", "涨粉", "爆款", "提示词", "智能体", "工作流", "自动化",
    "AI", "自媒体", "短视频",
]


@dataclass
class TrendItem:
    source: str
    title: str
    url: str | None = None
    heat: int = 0


class TrendSourceError(Exception):
    pass


def _get_json(url: str, timeout: float = 10.0) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": "ai-media-studio-trend-radar/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # network / decode errors surface as one type
        raise TrendSourceError(f"fetch failed: {url}") from exc


class DailyHotSource:
    """DailyHotApi style: GET {base}/{platform} -> {data: [{title, hot, url}]}."""

    def __init__(self, base_url: str, platforms: list[str] | None = None):
        self.base_url = base_url.rstrip("/")
        # 聚合抖音/小红书/微博。注：上游 DailyHotApi 目前无小红书路由，
        # 该平台请求失败会被容忍跳过，上游新增后自动生效。
        self.platforms = platforms or ["douyin", "xiaohongshu", "weibo"]

    def fetch(self) -> list[TrendItem]:
        items: list[TrendItem] = []
        errors = 0
        for platform in self.platforms:
            try:
                payload = _get_json(f"{self.base_url}/{platform}")
            except TrendSourceError:
                errors += 1
                continue
            for row in payload.get("data") or []:
                title = str(row.get("title") or "").strip()
                if not title:
                    continue
                heat = row.get("hot") or row.get("heat") or 0
                items.append(TrendItem(
                    source=f"dailyhot:{platform}", title=title,
                    url=row.get("url") or row.get("mobileUrl"),
                    heat=int(heat) if str(heat).isdigit() else 0,
                ))
        if not items and errors == len(self.platforms):
            raise TrendSourceError("all dailyhot platforms failed")
        return items


class WeiboHotSource:
    URL = "https://weibo.com/ajax/side/hotSearch"

    def fetch(self) -> list[TrendItem]:
        payload = _get_json(self.URL)
        rows = ((payload.get("data") or {}).get("realtime")) or []
        items = []
        for row in rows:
            title = str(row.get("word") or row.get("note") or "").strip()
            if title:
                items.append(TrendItem(
                    source="weibo", title=title,
                    url=f"https://s.weibo.com/weibo?q={title}",
                    heat=int(row.get("num") or 0),
                ))
        if not items:
            raise TrendSourceError("weibo hot list empty")
        return items


class SampleSource:
    """Offline sample rows so the pipeline can be verified without network."""

    def fetch(self) -> list[TrendItem]:
        return [
            TrendItem("sample", "AI工具又更新了，普通人怎么用", None, 980000),
            TrendItem("sample", "小红书运营新手避坑指南", None, 760000),
            TrendItem("sample", "今天的天气真不错", None, 500000),
            TrendItem("sample", "DeepSeek提示词模板分享", None, 640000),
        ]


def build_source(name: str, dailyhot_base_url: str = ""):
    if name == "sample":
        return SampleSource()
    if name == "weibo":
        return WeiboHotSource()
    if name == "dailyhot":
        if not dailyhot_base_url:
            raise TrendSourceError("TREND_DAILYHOT_BASE_URL not configured")
        return DailyHotSource(dailyhot_base_url)
    raise TrendSourceError(f"unknown trend source: {name}")


def match_keywords(title: str, keywords: list[str]) -> list[str]:
    lowered = title.lower()
    return [kw for kw in keywords if kw.lower() in lowered]


def score_item(item: TrendItem, matched: list[str]) -> float:
    if not matched:
        return 0.0
    return round(len(matched) * 10 + math.log10(max(item.heat, 1)), 2)


def ingest_trends(
    session: Session,
    workspace_id: UUID,
    items: list[TrendItem],
    keywords: list[str] | None = None,
    *,
    only_matched: bool = True,
) -> dict:
    keywords = keywords or DEFAULT_KEYWORDS
    now = datetime.now(timezone.utc)
    created = updated = skipped = 0
    for item in items:
        matched = match_keywords(item.title, keywords)
        if only_matched and not matched:
            skipped += 1
            continue
        existing = session.scalar(
            select(TrendCandidate).where(
                TrendCandidate.workspace_id == workspace_id,
                TrendCandidate.source == item.source,
                TrendCandidate.title == item.title,
            )
        )
        score = score_item(item, matched)
        if existing is None:
            session.add(TrendCandidate(
                workspace_id=workspace_id, source=item.source, title=item.title,
                url=item.url, heat=item.heat,
                matched_keywords=",".join(matched), score=score,
                status="pending", fetched_at=now,
            ))
            created += 1
        else:
            existing.heat = item.heat
            existing.score = score
            existing.matched_keywords = ",".join(matched)
            existing.url = item.url or existing.url
            existing.fetched_at = now
            updated += 1
    session.commit()
    return {"created": created, "updated": updated, "skipped": skipped,
            "total": len(items)}


def list_candidates(session: Session, workspace_id: UUID, status: str = "pending",
                    limit: int = 50) -> list[TrendCandidate]:
    return list(session.scalars(
        select(TrendCandidate)
        .where(TrendCandidate.workspace_id == workspace_id,
               TrendCandidate.status == status)
        .order_by(TrendCandidate.score.desc(), TrendCandidate.created_at.desc())
        .limit(limit)
    ))


def set_candidate_status(session: Session, workspace_id: UUID,
                         candidate_id: UUID, status: str) -> TrendCandidate | None:
    row = session.scalar(
        select(TrendCandidate).where(
            TrendCandidate.id == candidate_id,
            TrendCandidate.workspace_id == workspace_id,
        )
    )
    if row is None:
        return None
    row.status = status
    session.commit()
    session.refresh(row)
    return row
