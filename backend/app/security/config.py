"""Security and application configuration loaded from environment."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")

SESSION_COOKIE_NAME = "twiggy_session"
SESSION_TTL_HOURS = 24
MCP_TOKEN_TTL_HOURS = 24

_DEV_FALLBACK_APP_KEY: str | None = None
_DEV_FALLBACK_MCP_KEY: str | None = None


def get_environment() -> str:
    return os.getenv("ENVIRONMENT", "development").strip().lower()


def is_production() -> bool:
    return get_environment() == "production"


def get_app_secret_key() -> str:
    global _DEV_FALLBACK_APP_KEY
    val = os.getenv("APP_SECRET_KEY", "").strip()
    if val:
        return val
    if is_production():
        raise RuntimeError("APP_SECRET_KEY must be set in production.")
    if _DEV_FALLBACK_APP_KEY is None:
        _DEV_FALLBACK_APP_KEY = secrets.token_urlsafe(32)
    return _DEV_FALLBACK_APP_KEY


def get_mcp_token_signing_key() -> str:
    global _DEV_FALLBACK_MCP_KEY
    val = os.getenv("MCP_TOKEN_SIGNING_KEY", "").strip()
    if val:
        return val
    if is_production():
        raise RuntimeError("MCP_TOKEN_SIGNING_KEY must be set in production.")
    if _DEV_FALLBACK_MCP_KEY is None:
        _DEV_FALLBACK_MCP_KEY = secrets.token_urlsafe(32)
    return _DEV_FALLBACK_MCP_KEY


def get_google_client_id() -> str:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def get_frontend_origin() -> str:
    return os.getenv("FRONTEND_ORIGIN", "http://localhost:5173").strip()
