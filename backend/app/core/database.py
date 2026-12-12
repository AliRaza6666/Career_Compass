from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    pass


def engine_kwargs(s: Settings) -> dict:
    # pool_pre_ping drops dead connections (e.g. Supabase/Render idle timeouts).
    kwargs: dict = {"pool_pre_ping": True}
    if not s.database_url.startswith("sqlite"):  # SQLite pools don't take these options
        kwargs.update(
            pool_size=s.db_pool_size,
            max_overflow=s.db_max_overflow,
            pool_timeout=s.db_pool_timeout,
            pool_recycle=s.db_pool_recycle,
        )
    return kwargs


_settings = get_settings()
engine = create_engine(_settings.database_url, **engine_kwargs(_settings))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
