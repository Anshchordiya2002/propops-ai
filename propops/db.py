"""Engine and session handling."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from propops.config import get_settings
from propops.models import Base

_settings = get_settings()
engine = create_engine(
    _settings.database_url,
    connect_args={"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def content_hash(tenant_email: str, subject: str, body: str) -> str:
    """Identity of a message by its content, so a forward or a retry is not a duplicate."""
    joined = f"{tenant_email.strip().lower()}|{subject.strip()}|{body.strip()}"
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()
