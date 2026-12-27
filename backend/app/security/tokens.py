"""JWT issuance and verification for browser sessions and MCP Bearer tokens."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from .config import (
    MCP_TOKEN_TTL_HOURS,
    SESSION_TTL_HOURS,
    get_app_secret_key,
    get_mcp_token_signing_key,
)

ALGORITHM = "HS256"
TYP_SESSION = "session"
TYP_MCP_BEARER = "mcp_bearer"


class TokenError(ValueError):
    """Raised when a session or MCP Bearer token is invalid or expired."""


def create_session_token(user_id: str) -> str:
    """Create a signed HS256 token for HttpOnly browser session cookies."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "typ": TYP_SESSION,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(hours=SESSION_TTL_HOURS),
    }
    return jwt.encode(payload, get_app_secret_key(), algorithm=ALGORITHM)


def verify_session_token(token: str) -> dict[str, Any]:
    """Verify a browser session token and return its claims."""
    try:
        claims = jwt.decode(token, get_app_secret_key(), algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid or expired session token.") from exc

    if claims.get("typ") != TYP_SESSION or not claims.get("sub"):
        raise TokenError("Invalid session token type or subject.")
    return claims


def create_mcp_bearer_token(user_id: str, *, is_eval: bool = False) -> str:
    """Create a signed HS256 Bearer token usable on REST API and /mcp."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": user_id,
        "typ": TYP_MCP_BEARER,
        "eval": bool(is_eval),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(hours=MCP_TOKEN_TTL_HOURS),
    }
    return jwt.encode(payload, get_mcp_token_signing_key(), algorithm=ALGORITHM)


def verify_mcp_bearer_token(token: str) -> dict[str, Any]:
    """Verify an MCP/API Bearer token and return its claims."""
    try:
        claims = jwt.decode(token, get_mcp_token_signing_key(), algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid or expired Bearer token.") from exc

    if claims.get("typ") != TYP_MCP_BEARER or not claims.get("sub"):
        raise TokenError("Invalid Bearer token type or subject.")
    return claims
