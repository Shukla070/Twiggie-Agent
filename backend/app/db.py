"""Database connection."""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

# pool_pre_ping checks a pooled connection before use, so a database restart is survivable.
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """One transaction per request: commit if it succeeds, roll back if it raises."""
    with SessionLocal.begin() as session:
        yield session
