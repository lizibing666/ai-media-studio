"""Auto pipeline with mocked adapters: no paid calls, real state flow."""

import json
import tempfile
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
import app.models  # noqa: F401
from app.models import ContentIdea, Project, Workspace
from app.models.ops import PublishPackage
from app.services.ai_adapter import ChatResult
from app.services.auto_pipeline import PipelineDeps, create_run, parse_script, run_pipeline
from app.services.ops import ops_overview, pending_for_owner


@pytest.fixture(scope="module")
def engine():
    pgserver = pytest.importorskip("pgserver")
    server = pgserver.get_server(tempfile.mkdtemp())
    eng = create_engine(server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.create_all(eng)
    yield eng
    server.cleanup()


def _seed(session):
    ws = Workspace(id=uuid4(), slug=f"local-{uuid4().hex[:8]}", name="Local", status="active")
    session.add(ws)
    session.flush()
    project = Project(workspace_id=ws.id, slug=f"p-{uuid4().hex[:8]}",
                      title="P", status="active")
    session.add(project)
    session.flush()
    idea = ContentIdea(workspace_id=ws.id, project_id=project.id,
                       title="AI员工做自媒体", brief="介绍10名员工", status="active")
    session.add(idea)
    session.commit()
    return ws, idea


def _deps(tmp):
    script = {
        "title": "10个AI员工给我打工",
        "caption": "全自动流水线实测",
        "topics": "#AI工具 #自媒体运营",
        "shots": [
            {"narration": "我有十个AI员工，每天自动干活。", "image_prompt": "cartoon office"},
            {"narration": "选题通过后，脚本画面配音全自动。", "image_prompt": "robot editing"},
        ],
    }
    return PipelineDeps(
        chat=lambda settings, system, user: ChatResult(
            text=json.dumps(script, ensure_ascii=False),
            input_tokens=500, output_tokens=300),
        image=lambda settings, prompt: SimpleNamespace(url=None, payload=b"\xff\xd8img"),
        download=lambda url: b"img",
        voice=lambda settings, text: b"mp3-bytes",
        compose=lambda shots, output: (
            output.write_bytes(b"mp4"),
            SimpleNamespace(duration_seconds=12.0, output_path=output),
        )[1],
        settings=Settings(),
        storage_root=tmp,
    )


def test_full_chain_creates_dual_packages_with_cost(engine, tmp_path, monkeypatch):
    import app.services.auto_pipeline as ap
    import app.services.ops as ops

    monkeypatch.setattr(ap, "get_storage_root", lambda: tmp_path)
    monkeypatch.setattr(ops, "get_storage_root", lambda: tmp_path)
    with Session(engine) as session:
        ws, idea = _seed(session)
        run = create_run(session, ws.id, idea)
        done = run_pipeline(session, run.id, deps=_deps(tmp_path))
        assert done.status == "succeeded" and done.stage == "done" and done.progress == 100
        assert done.image_count == 2 and done.tts_chars > 0
        # 文案 500/300 token、生图 2 张、配音按字符，单价为配置默认值
        assert done.cost_image_cny == pytest.approx(0.24)
        assert done.cost_ai_cny == pytest.approx(500 / 1e6 * 2 + 300 / 1e6 * 8)
        assert done.cost_total_cny == pytest.approx(
            done.cost_ai_cny + done.cost_image_cny + done.cost_tts_cny)
        packages = session.query(PublishPackage).filter_by(workspace_id=ws.id).all()
        assert {p.platform for p in packages} == {"douyin", "xiaohongshu"}
        pending = pending_for_owner(session, ws.id)
        assert len(pending["publish"]) == 2
        assert all(p["cost"] and p["cost"]["total_cny"] > 0 for p in pending["publish"])
        overview = ops_overview(session, ws.id)
        assert overview["month_cost_cny"] == pytest.approx(done.cost_total_cny)


def test_failure_bubbles_to_inbox(engine, tmp_path):
    def boom(settings, system, user):
        raise RuntimeError("provider down")

    deps = _deps(tmp_path)
    deps.chat = boom
    with Session(engine) as session:
        ws, idea = _seed(session)
        run = create_run(session, ws.id, idea)
        failed = run_pipeline(session, run.id, deps=deps)
        assert failed.status == "failed" and "provider down" in failed.error
        pending = pending_for_owner(session, ws.id)
        assert pending["failures"] and pending["failures"][0]["id"] == str(run.id)


def test_parse_script_fallback_and_title_cap():
    script = parse_script("第一句口播\n第二句口播", "这是一个超过二十个字的选题标题啊啊啊啊啊")
    assert len(script.title) <= 20 and len(script.shots) == 2


def test_deepseek_key_alias(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    monkeypatch.delenv("AI_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.ai_api_key == "sk-test"
    assert settings.ai_provider == "deepseek" and settings.ai_model
