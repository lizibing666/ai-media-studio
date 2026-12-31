"""Static checks that B2-1 stays inside the accepted schema and lock boundary."""

from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]

_SERVICE_FILES = (
    "app/services/content_ideas.py",
    "app/services/workflow_definitions.py",
    "app/services/workflow_instances.py",
)
_MIGRATIONS = {
    "9c4e7b2a1d60_create_content_workflow_tables.py",
    "a2b4954af564_create_core_business_tables.py",
    "b7e4c1a90d25_add_workflow_step_run_leases.py",
    "e6b14c9f2a73_add_asset_status.py",
    "c8f2a91d4e70_add_asset_review_links.py",
    "d4a91c70e2b8_add_shot_breakdown_tables.py",
    "e7c2b19a4f31_add_image_generation_tasks.py",
    "f3a81c6d2e90_add_video_production_jobs.py",
    "b9d2e4a71c08_add_voice_generation_tasks.py",
    "c4a8e21d90b3_add_subtitle_and_compose.py",
}


def _text(relative: str) -> str:
    return (API_ROOT / relative).read_text(encoding="utf-8")


def test_workflow_services_do_not_commit_or_open_savepoints() -> None:
    for relative in _SERVICE_FILES:
        source = _text(relative)
        assert "session.commit(" not in source
        assert "begin_nested(" not in source
        assert "SAVEPOINT" not in source
        assert "VideoTask" not in source
        lowered = source.lower()
        assert "deepseek" not in lowered
        assert "openai" not in lowered
        assert "celery" not in lowered
        assert "redis" not in lowered
        assert "alembic" not in lowered


def test_instance_service_does_not_claim_step_runs() -> None:
    source = _text("app/services/workflow_instances.py")
    assert "lock_step_runs" not in source
    assert "video_task_id" not in source
    assert 'status="draft"' in source


def test_no_new_alembic_migration_was_added() -> None:
    names = {path.name for path in (API_ROOT / "alembic" / "versions").glob("*.py")}
    assert names == _MIGRATIONS


def test_b1_lock_module_is_still_the_only_lock_rank() -> None:
    source = _text("app/services/workflow_locks.py")
    assert 'LOCK_ORDER = (\n    "project"' in source
    for relative in _SERVICE_FILES:
        service = _text(relative)
        assert "workflow_write" in service
        assert "with_for_update" not in service
