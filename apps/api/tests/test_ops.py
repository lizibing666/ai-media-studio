"""Ops: trend radar matching, metrics import, overview shape."""

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
import app.models  # noqa: F401
from app.models import Workspace
from app.services.ops import import_metrics_csv, ops_overview, upsert_metric
from app.services.trends import (
    SampleSource,
    TrendItem,
    ingest_trends,
    list_candidates,
    match_keywords,
    score_item,
    set_candidate_status,
)


@pytest.fixture(scope="module")
def session():
    pgserver = pytest.importorskip("pgserver")
    import tempfile
    server = pgserver.get_server(tempfile.mkdtemp())
    engine = create_engine(server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.create_all(engine)
    with Session(engine) as sess:
        yield sess
    server.cleanup()


@pytest.fixture()
def workspace(session):
    ws = Workspace(id=uuid4(), slug=f"local-{uuid4().hex[:8]}", name="Local", status="active")
    session.add(ws)
    session.commit()
    return ws


def test_keyword_matching_and_score():
    matched = match_keywords("AI工具和抖音运营干货", ["AI工具", "抖音运营", "美食"])
    assert matched == ["AI工具", "抖音运营"]
    assert score_item(TrendItem("s", "t", heat=10000), matched) > 20
    # 未命中给热度小分，明显低于命中项
    assert 0 < score_item(TrendItem("s", "t", heat=10000), []) < 1


def test_ingest_sample_keeps_unmatched_low_score(session, workspace):
    result = ingest_trends(session, workspace.id, SampleSource().fetch())
    assert result["created"] == 4
    assert result["skipped"] == 0
    rows = list_candidates(session, workspace.id)
    assert len(rows) == 4
    assert all(r.status == "pending" for r in rows)
    # 未命中的排最后且分数低
    assert rows[-1].matched_keywords == ""
    assert rows[-1].score < rows[0].score
    # re-ingest updates instead of duplicating
    again = ingest_trends(session, workspace.id, SampleSource().fetch())
    assert again["created"] == 0 and again["updated"] == 4


def test_ingest_keeps_top_unmatched_only(session, workspace):
    items = [TrendItem("s", f"天气预报{i}", None, 1000 + i) for i in range(50)]
    result = ingest_trends(session, workspace.id, items)
    # 50 条全未命中也保留热度 Top 20，不再新增 0
    assert result["created"] == 20
    assert result["skipped"] == 30
    rows = list_candidates(session, workspace.id)
    assert rows[0].heat == 1049


def test_approve_candidate(session, workspace):
    ingest_trends(session, workspace.id, SampleSource().fetch())
    row = list_candidates(session, workspace.id)[0]
    approved = set_candidate_status(session, workspace.id, row.id, "approved")
    assert approved.status == "approved"
    assert set_candidate_status(session, workspace.id, uuid4(), "approved") is None


def test_metrics_upsert_and_csv_import(session, workspace):
    upsert_metric(session, workspace.id, {
        "platform": "douyin", "metric_date": date(2027, 1, 1),
        "content_title": "第一条", "views": 1000, "likes": 50,
        "comments": 5, "shares": 2, "followers_gained": 3, "source": "manual",
    })
    csv_text = (
        "platform,metric_date,content_title,views,likes,comments,shares,followers_gained\n"
        "xiaohongshu,2027-01-01,笔记一,500,40,6,1,2\n"
        "bad,2027-01-01,x,1,1,1,1,1\n"
    )
    result = import_metrics_csv(session, workspace.id, csv_text)
    assert result == {"imported": 1, "skipped": 1}
    overview = ops_overview(session, workspace.id)
    platforms = {p["platform"]: p for p in overview["platforms"]}
    assert platforms["douyin"]["views"] == 1000
    assert platforms["xiaohongshu"]["likes"] == 40
    assert len(overview["employees"]) == 10
    assert len(overview["pipeline"]) == 9


def test_pending_for_owner_and_decisions(session, workspace):
    from app.models import ContentIdea, Project
    from app.services.ops import decide_idea, mark_published, pending_for_owner
    from app.models.ops import PublishPackage, TrendCandidate
    from datetime import datetime, timezone

    project = Project(id=uuid4(), workspace_id=workspace.id, slug="p1",
                      title="P", status="active")
    session.add(project)
    session.flush()
    idea = ContentIdea(id=uuid4(), workspace_id=workspace.id,
                       project_id=project.id, title="草稿选题", brief="简介",
                       status="draft")
    trend = TrendCandidate(id=uuid4(), workspace_id=workspace.id, source="sample",
                           title="热点选题", heat=100, matched_keywords="AI工具",
                           score=88, status="pending",
                           fetched_at=datetime.now(timezone.utc))
    session.add_all([idea, trend])
    session.commit()

    pending = pending_for_owner(session, workspace.id)
    kinds = {(t["kind"], t["title"]) for t in pending["topics"]}
    assert ("idea", "草稿选题") in kinds
    assert ("trend", "热点选题") in kinds

    decided = decide_idea(session, workspace.id, idea.id, True)
    assert decided.status == "active"
    pending = pending_for_owner(session, workspace.id)
    assert all(t["title"] != "草稿选题" for t in pending["topics"])
    assert mark_published(session, workspace.id, uuid4()) is None
