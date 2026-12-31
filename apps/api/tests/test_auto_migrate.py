from unittest.mock import patch

from app.core.config import Settings
from app.db import migrate


def test_auto_migrate_defaults_on():
    assert Settings().auto_migrate is True


def test_run_migrations_upgrades_to_head():
    with patch.object(migrate.command, "upgrade") as upgrade:
        migrate.run_migrations()
    config, revision = upgrade.call_args.args
    assert revision == "head"
    assert config.get_main_option("script_location").endswith("alembic")
