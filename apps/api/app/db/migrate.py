"""Run Alembic migrations automatically at backend startup.

Local single-user deployment: the owner should never need to run
``alembic upgrade head`` by hand after pulling new code. Migrations are
idempotent (already-applied revisions are skipped by Alembic).

If a previous backend process is stuck mid-migration it can hold a
database lock; instead of hanging forever we time out (see alembic
env lock_timeout), log clearly, and retry a few times. The start
script also kills stale backend processes before launching a new one.
"""

import logging
import time
from pathlib import Path

from alembic import command
from alembic.config import Config

API_ROOT = Path(__file__).resolve().parents[2]
logger = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )


def run_migrations(retries: int = 5) -> None:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            logger.info("Running database migrations (attempt %s/%s)...", attempt, retries)
            command.upgrade(config, "head")
            logger.info("Database migrations done.")
            return
        except Exception as exc:  # lock timeout etc. — retry, then surface
            last_error = exc
            logger.warning("Migration attempt %s failed: %r", attempt, exc)
            if attempt < retries:
                time.sleep(3)
    raise RuntimeError(f"Database migration failed after {retries} attempts") from last_error
