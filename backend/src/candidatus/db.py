"""Database engine and sessions."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import Session

from candidatus.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Create the engine from settings.

    Returns:
        One engine for the life of the process.
    """
    settings = get_settings().database
    url = make_url(settings.url)
    if url.drivername in {"postgres", "postgresql"}:  # As database hosts write it.
        url = url.set(drivername="postgresql+psycopg")
    password = settings.password()
    if password:
        url = url.set(password=password)
    connect_args: dict[str, Any] = {}
    if not settings.prepared_statements:
        connect_args["prepare_threshold"] = None
    return create_engine(
        url, pool_size=settings.pool_size, pool_pre_ping=True, connect_args=connect_args
    )


def get_db() -> Iterator[Session]:
    """Provide one transaction per request.

    Yields:
        A session. It commits when the endpoint succeeds and rolls back when it fails.
    """
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
        session.commit()
