"""Run Alembic migrations automatically at backend startup.

Local single-user deployment: the owner should never need to run
``alembic upgrade head`` by hand after pulling new code. Migrations are
idempotent (already-applied revisions are skipped by Alembic).
"""

from pathlib import Path

from alembic import command
from alembic.config import Config

API_ROOT = Path(__file__).resolve().parents[2]


def run_migrations() -> None:
    config = Config(str(API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    command.upgrade(config, "head")
