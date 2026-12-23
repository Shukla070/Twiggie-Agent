"""Alembic setup: connects migrations to our settings and tables."""

from alembic import context
from sqlalchemy import create_engine

from app.config import settings
from app.models import Base

if context.is_offline_mode():
    raise SystemExit("Offline migrations are not supported. Start the database first.")

with create_engine(settings.database_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
