"""REST API endpoints for per-user MCP & API Bearer token management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User
from app.models.api_token import ApiToken
from app.security.deps import get_current_user
from app.services.api_token_service import (
    create_api_token,
    get_api_token,
    list_api_tokens,
    revoke_api_token,
    token_status,
)

router = APIRouter(prefix="/api/tokens", tags=["tokens"])

TokenStatus = Literal["active", "expired", "revoked"]


class CreateTokenRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120, description="Human-readable token label")
    expires_in_days: int | None = Field(
        default=30,
        description="Expiration in days: 1, 7, 30, 90, or null for Never",
    )


class ApiTokenMetadataResponse(BaseModel):
    id: str
    label: str
    token_prefix: str
    status: TokenStatus
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class CreatedApiTokenResponse(ApiTokenMetadataResponse):
    token: str
    mcp_url: str
    claude_code_config: str
    cursor_config: dict


def _to_metadata(row: ApiToken) -> ApiTokenMetadataResponse:
    return ApiTokenMetadataResponse(
        id=row.id,
        label=row.label,
        token_prefix=row.token_prefix,
        status=token_status(row),  # type: ignore[arg-type]
        expires_at=row.expires_at,
        last_used_at=row.last_used_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
    )


def _build_mcp_url(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}/mcp/"


@router.post("", response_model=CreatedApiTokenResponse, status_code=status.HTTP_201_CREATED)
def generate_token(
    payload: CreateTokenRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CreatedApiTokenResponse:
    """Generate a new `twg_live_` Bearer token. Plaintext is returned ONLY once."""
    try:
        row, raw_token = create_api_token(
            db,
            user_id=current_user.id,
            label=payload.label,
            expires_in_days=payload.expires_in_days,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    mcp_url = _build_mcp_url(request)
    claude_cli = (
        f'claude mcp add --transport http twiggy-genie {mcp_url} '
        f'--header "Authorization: Bearer {raw_token}"'
    )
    cursor_json = {
        "mcpServers": {
            "twiggy-genie": {
                "type": "http",
                "url": mcp_url,
                "headers": {
                    "Authorization": f"Bearer {raw_token}",
                },
            }
        }
    }

    meta = _to_metadata(row)
    return CreatedApiTokenResponse(
        **meta.model_dump(),
        token=raw_token,
        mcp_url=mcp_url,
        claude_code_config=claude_cli,
        cursor_config=cursor_json,
    )


@router.get("", response_model=list[ApiTokenMetadataResponse])
def list_tokens(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ApiTokenMetadataResponse]:
    """List all API tokens owned by the authenticated user (hashes & secrets never exposed)."""
    rows = list_api_tokens(db, user_id=current_user.id)
    return [_to_metadata(r) for r in rows]


@router.get("/{token_id}", response_model=ApiTokenMetadataResponse)
def get_token(
    token_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiTokenMetadataResponse:
    """Get metadata for a single API token owned by the authenticated user."""
    row = get_api_token(db, user_id=current_user.id, token_id=token_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API token not found.",
        )
    return _to_metadata(row)


@router.delete("/{token_id}", response_model=ApiTokenMetadataResponse)
def delete_token(
    token_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiTokenMetadataResponse:
    """Revoke an API token owned by the authenticated user."""
    row = revoke_api_token(db, user_id=current_user.id, token_id=token_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API token not found.",
        )
    return _to_metadata(row)
