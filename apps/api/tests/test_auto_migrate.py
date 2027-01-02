from unittest.mock import patch

from app.core.config import Settings
from app.db import migrate


def test_auto_migrate_defaults_on():
    assert Settings().auto_migrate is True


def test_run_migrations_upgrades_to_head():
    with patch.object(migrate, "repair_unknown_revision"), \
            patch.object(migrate.command, "upgrade") as upgrade:
        migrate.run_migrations()
    config, revision = upgrade.call_args.args
    assert revision == "head"
    assert config.get_main_option("script_location").endswith("alembic")


def test_infer_revision_from_schema_markers():
    assert migrate._infer_revision(set(), {}) == "base"
    tables = {
        "workspaces", "assets", "workflow_definitions",
        "workflow_step_run_lease_events", "shot_breakdowns",
        "image_generation_tasks", "video_production_jobs",
        "voice_generation_tasks",
    }
    columns = {
        "assets": {"status", "content_idea_id"},
        "video_production_jobs": {"composed_asset_id"},
    }
    # Schema through video composition, ops tables not yet created.
    assert migrate._infer_revision(tables, columns) == "g4b91d2c7a10"
    tables.add("trend_candidates")
    assert migrate._infer_revision(tables, columns) == "h5c82e6b3f19"
