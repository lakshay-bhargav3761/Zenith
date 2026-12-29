from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import date, datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _tz():
    from zoneinfo import ZoneInfo

    from app.core.config import settings

    return ZoneInfo(settings.app_timezone)


def local_today() -> date:
    """Today's date in the application timezone (stored timestamps are naive UTC)."""
    return datetime.now(_tz()).date()


def local_now() -> datetime:
    """Current time in the application timezone, for text shown to the student."""
    return datetime.now(_tz())


def local_date(dt_utc: datetime) -> date:
    """Calendar day, in the application timezone, of a naive-UTC timestamp."""
    return dt_utc.replace(tzinfo=timezone.utc).astimezone(_tz()).date()


def local_day_start_utc(d: date) -> datetime:
    """Naive-UTC instant at which local day `d` begins."""
    return datetime(d.year, d.month, d.day, tzinfo=_tz()).astimezone(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # enforce FK constraints on SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return eng


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
