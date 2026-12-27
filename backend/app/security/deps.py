"""FastAPI authentication dependencies."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.models import User
from app.services.api_token_service import (
    ApiTokenError,
    is_api_token,
    verify_and_touch_api_token,
)

from .config import SESSION_COOKIE_NAME
from .tokens import TokenError, verify_mcp_bearer_token, verify_session_token


def _extract_bearer_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        return None
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
        )
    return parts[1].strip()


def resolve_user_id_from_request(request: Request) -> str:
    """Resolve authenticated user_id from Bearer token or HttpOnly session cookie."""
    bearer = _extract_bearer_token(request)
    if bearer is not None:
        if is_api_token(bearer):
            with SessionLocal() as db:
                try:
                    token_row = verify_and_touch_api_token(db, bearer)
                    return token_row.user_id
                except ApiTokenError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail=str(exc),
                    ) from exc
        try:
            claims = verify_mcp_bearer_token(bearer)
        except TokenError:
            # Also allow signed browser session tokens passed as Bearer
            try:
                claims = verify_session_token(bearer)
            except TokenError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=str(exc),
                ) from exc
        return str(claims["sub"])

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        try:
            claims = verify_session_token(cookie_token)
            return str(claims["sub"])
        except TokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
    )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Return the authenticated User ORM row scoped to the verified token."""
    user_id = resolve_user_id_from_request(request)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User for token no longer exists.",
        )
    return user
