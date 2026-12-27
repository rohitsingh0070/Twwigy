"""SQLAlchemy 2.0 engine and session factory configured for Neon PostgreSQL."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

# Load root .env if present (without overriding already-exported env vars)
ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")


def normalize_neon_url(raw_url: str) -> str:
    """Normalize a Neon PostgreSQL connection string for SQLAlchemy + psycopg v3.

    - Converts postgres:// or postgresql:// to postgresql+psycopg://
    - Ensures sslmode=require is present for Neon connections
    """
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif not url.startswith("postgresql+psycopg://"):
        raise ValueError(
            "DATABASE_URL must be a PostgreSQL connection string for Neon "
            "(starting with postgres://, postgresql://, or postgresql+psycopg://)."
        )

    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.setdefault("sslmode", "require")
    return urlunparse(parsed._replace(query=urlencode(query)))


def get_database_url() -> str:
    """Return normalized pooled Neon DATABASE_URL from environment."""
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        raise RuntimeError(
            "DATABASE_URL is not set. Add your Neon PostgreSQL pooled connection string "
            "to .env (see .env.example) before running the app or seeding."
        )
    return normalize_neon_url(raw)


def get_direct_database_url() -> str:
    """Return normalized direct (unpooled) Neon URL for Alembic migrations.

    Falls back to DATABASE_URL if DIRECT_DATABASE_URL is not set.
    """
    raw = os.getenv("DIRECT_DATABASE_URL", "").strip() or os.getenv("DATABASE_URL", "").strip()
    if not raw:
        raise RuntimeError(
            "Neither DIRECT_DATABASE_URL nor DATABASE_URL is set. Add your Neon "
            "PostgreSQL connection strings to .env (see .env.example)."
        )
    return normalize_neon_url(raw)


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Lazily create and cache the SQLAlchemy engine for Neon PostgreSQL."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            get_database_url(),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            future=True,
        )
    return _engine


def SessionLocal() -> Session:
    """Create a new SQLAlchemy Session bound to the Neon engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
            future=True,
        )
    return _session_factory()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
