"""SQL database access (Postgres on Render, SQLite allowed for local development)."""

import logging
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import get_settings

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 5
_POSTGRES_PREFIXES = ("postgres://", "postgresql://")
_PSYCOPG_PREFIX = "postgresql+psycopg://"


def normalize_database_url(url: str) -> str:
    """Return a SQLAlchemy URL that uses the psycopg 3 driver for Postgres.

    Render provides ``postgresql://...`` URLs, which SQLAlchemy would map to psycopg2.
    """
    url = url.strip()
    if not url:
        raise ValueError("DATABASE_URL is empty")
    for prefix in _POSTGRES_PREFIXES:
        if url.startswith(prefix):
            return _PSYCOPG_PREFIX + url[len(prefix):]
    return url


@lru_cache
def get_engine() -> Engine | None:
    """Return the shared engine, or None when DATABASE_URL is not configured."""
    database_url = get_settings().database_url
    if not database_url:
        return None
    url = normalize_database_url(database_url)
    connect_args = {"connect_timeout": CONNECT_TIMEOUT_SECONDS} if url.startswith(_PSYCOPG_PREFIX) else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def check_postgres() -> bool:
    engine = get_engine()
    if engine is None:
        return False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("SQL database check failed")
        return False
