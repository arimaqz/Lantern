from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from lantern.config import settings


def _build_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=8,
        max_overflow=4,
        hide_parameters=True,
    )


@lru_cache
def engine() -> Engine:
    return _build_engine(settings().database_url)


@lru_cache
def maintenance_engine() -> Engine:
    return _build_engine(settings().maintenance_database_url)
