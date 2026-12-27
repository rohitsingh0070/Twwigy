"""Evaluation token endpoint matching the exact project contract."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User, UserProfile
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.security import create_mcp_bearer_token

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post(
    "/token",
    response_model=EvalTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Create a fresh isolated evaluation user and return its Bearer token",
)
def create_eval_token(
    payload: EvalTokenRequest,
    db: Session = Depends(get_db),
) -> EvalTokenResponse:
    """Critical contract:

    Accepts diet, allergens, city, and optional budget; creates a fresh isolated
    evaluation user; returns {"token": "..."} usable as the MCP Bearer token.
    """
    user_id = str(uuid.uuid4())
    short_id = user_id[:8]
    user = User(
        id=user_id,
        name=payload.name or f"Eval User {short_id}",
        email=f"eval-{user_id}@twiggy.local",
        google_id=None,
        is_eval=True,
    )
    profile = UserProfile(
        user_id=user_id,
        address=payload.address or f"{payload.city} Central",
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.budget,
    )
    db.add(user)
    db.add(profile)
    db.commit()

    token = create_mcp_bearer_token(user_id=user_id, is_eval=True)
    return EvalTokenResponse(token=token)
