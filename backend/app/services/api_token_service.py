"""Secure opaque API / MCP Bearer token service backed by Neon PostgreSQL.

Security invariants:
- Plaintext tokens use prefix `twg_live_` + 256 bits of CSPRNG entropy.
- Only SHA-256 hex digests are stored in `api_tokens.token_hash`.
- Plaintext token is returned exactly once upon creation and never logged.
- Every lookup enforces ownership (`user_id`), revocation (`revoked_at`), and expiry (`expires_at`).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.api_token import ApiToken

API_TOKEN_PREFIX = "twg_live_"
ALLOWED_EXPIRATION_DAYS = {1, 7, 30, 90}


class ApiTokenError(ValueError):
    """Raised when an API Bearer token is invalid, expired, or revoked."""


def is_api_token(raw_token: str) -> bool:
    return raw_token.startswith(API_TOKEN_PREFIX)


def hash_api_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _make_prefix(raw_token: str) -> str:
    return f"{raw_token[:16]}..."


def token_status(row: ApiToken, now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    if row.revoked_at is not None:
        return "revoked"
    if row.expires_at is not None:
        exp = row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= current:
            return "expired"
    return "active"


def create_api_token(
    db: Session,
    *,
    user_id: str,
    label: str,
    expires_in_days: int | None,
) -> tuple[ApiToken, str]:
    """Generate a unique `twg_live_` token, store only its SHA-256 hash, return (row, plaintext)."""
    clean_label = label.strip()
    if not clean_label:
        raise ValueError("Token label is required.")
    if expires_in_days is not None and expires_in_days not in ALLOWED_EXPIRATION_DAYS:
        raise ValueError("Expiration must be one of 1, 7, 30, 90 days, or Never (null).")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=expires_in_days) if expires_in_days is not None else None

    for _attempt in range(5):
        raw_token = f"{API_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
        row = ApiToken(
            id=str(uuid.uuid4()),
            user_id=user_id,
            label=clean_label[:120],
            token_prefix=_make_prefix(raw_token),
            token_hash=hash_api_token(raw_token),
            expires_at=expires_at,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            return row, raw_token
        except IntegrityError:
            db.rollback()

    raise RuntimeError("Could not generate a unique API token. Please try again.")


def list_api_tokens(db: Session, *, user_id: str) -> list[ApiToken]:
    stmt = (
        select(ApiToken)
        .where(ApiToken.user_id == user_id)
        .order_by(ApiToken.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def get_api_token(db: Session, *, user_id: str, token_id: str) -> ApiToken | None:
    stmt = select(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == user_id)
    return db.scalar(stmt)


def revoke_api_token(db: Session, *, user_id: str, token_id: str) -> ApiToken | None:
    row = get_api_token(db, user_id=user_id, token_id=token_id)
    if row is None:
        return None
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return row


def verify_and_touch_api_token(db: Session, raw_token: str) -> ApiToken:
    """Validate an opaque `twg_live_` token by SHA-256 hash, check revocation/expiry, update last_used_at."""
    if not is_api_token(raw_token):
        raise ApiTokenError("Invalid API token format.")

    digest = hash_api_token(raw_token)
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest))
    if row is None or not hmac.compare_digest(row.token_hash, digest):
        raise ApiTokenError("Invalid API Bearer token.")

    if row.revoked_at is not None:
        raise ApiTokenError("This API Bearer token has been revoked.")

    now = datetime.now(timezone.utc)
    if row.expires_at is not None:
        exp = row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            raise ApiTokenError("This API Bearer token has expired.")

    row.last_used_at = now
    db.commit()
    db.refresh(row)
    return row
