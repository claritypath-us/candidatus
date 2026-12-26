"""Runs migrations with the app's own database settings."""

from alembic import context

from candidatus.db import get_engine
from candidatus.models import Base

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
