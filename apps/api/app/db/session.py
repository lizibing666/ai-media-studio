from sqlalchemy import Engine, create_engine

from app.core.config import get_settings


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url if database_url is not None else get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return create_engine(url, pool_pre_ping=True)
