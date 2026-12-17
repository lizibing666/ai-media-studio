from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared metadata. Business tables are registered by app.models."""
