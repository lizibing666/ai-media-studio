"""Run Alembic migrations automatically at backend startup.

Local single-user deployment: the owner should never need to run
``alembic upgrade head`` by hand after pulling new code. Migrations are
idempotent (already-applied revisions are skipped by Alembic).

If a previous backend process is stuck mid-migration it can hold a
database lock; instead of hanging forever we time out (see alembic
env lock_timeout), log clearly, and retry a few times. The start
script also kills stale backend processes before launching a new one.

A local database can also record a revision whose migration file no
longer exists (e.g. an unmerged local experiment). Alembic then fails
with "Can't locate revision". Before upgrading we detect that case,
infer the real schema state from marker tables/columns, and stamp the
matching known revision. Only the alembic_version row changes; no
business data is touched.
"""

import logging
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

API_ROOT = Path(__file__).resolve().parents[2]
logger = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

# Ordered (revision, marker table, marker column or None). The marker
# is created by that revision, so its presence proves the revision ran.
_SCHEMA_MARKERS: list[tuple[str, str, str | None]] = [
    ("a2b4954af564", "workspaces", None),
    ("e6b14c9f2a73", "assets", "status"),
    ("9c4e7b2a1d60", "workflow_definitions", None),
    ("b7e4c1a90d25", "workflow_step_run_lease_events", None),
    ("c8f2a91d4e70", "assets", "content_idea_id"),
    ("d4a91c70e2b8", "shot_breakdowns", None),
    ("e7c2b19a4f31", "image_generation_tasks", None),
    ("f3a81c6d2e90", "video_production_jobs", None),
    ("b9d2e4a71c08", "voice_generation_tasks", None),
    ("g4b91d2c7a10", "video_production_jobs", "composed_asset_id"),
    ("h5c82e6b3f19", "trend_candidates", None),
]


def _infer_revision(tables: set[str], columns: dict[str, set[str]]) -> str:
    """Highest known revision whose marker (and all earlier) exists."""
    inferred = "base"
    for revision, table, column in _SCHEMA_MARKERS:
        if table not in tables:
            break
        if column is not None and column not in columns.get(table, set()):
            break
        inferred = revision
    return inferred


def repair_unknown_revision(config: Config) -> None:
    """Stamp a known revision if alembic_version points nowhere."""
    from app.core.config import get_settings

    script = ScriptDirectory.from_config(config)
    known = {rev.revision for rev in script.walk_revisions()}
    engine = create_engine(get_settings().database_url)
    try:
        with engine.connect() as conn:
            if "alembic_version" not in inspect(conn).get_table_names():
                return
            current = conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalars().all()
            unknown = [v for v in current if v not in known]
            if not unknown:
                return
            inspector = inspect(conn)
            tables = set(inspector.get_table_names())
            columns = {
                table: {c["name"] for c in inspector.get_columns(table)}
                for table in tables
            }
            inferred = _infer_revision(tables, columns)
            logger.warning(
                "alembic_version has unknown revision(s) %s; schema matches "
                "known revision %s, stamping it (data untouched)",
                unknown, inferred,
            )
            # command.stamp() itself refuses unknown current revisions,
            # so rewrite the version row directly.
            conn.commit()
            with conn.begin():
                conn.execute(text("DELETE FROM alembic_version"))
                if inferred != "base":
                    conn.execute(
                        text("INSERT INTO alembic_version (version_num) "
                             "VALUES (:rev)"),
                        {"rev": inferred},
                    )
    finally:
        engine.dispose()


def run_migrations(retries: int = 5) -> None:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            logger.info("Running database migrations (attempt %s/%s)...", attempt, retries)
            repair_unknown_revision(config)
            command.upgrade(config, "head")
            logger.info("Database migrations done.")
            return
        except Exception as exc:  # lock timeout etc. — retry, then surface
            last_error = exc
            logger.warning("Migration attempt %s failed: %r", attempt, exc)
            if attempt < retries:
                time.sleep(3)
    raise RuntimeError(f"Database migration failed after {retries} attempts") from last_error
