"""Authenticated user and profile endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User, UserProfile
from app.schemas.auth import (
    UserMeResponse,
    UserProfileResponse,
    UserProfileUpdateRequest,
)
from app.security import get_current_user

router = APIRouter(prefix="/api/users", tags=["users"])


def _serialize_user_me(user: User, profile: UserProfile) -> UserMeResponse:
    return UserMeResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        is_eval=user.is_eval,
        profile=UserProfileResponse(
            address=profile.address,
            city=profile.city,
            diet=profile.diet,  # type: ignore[arg-type]
            allergens=list(profile.allergens or []),
            default_budget=float(profile.default_budget)
            if profile.default_budget is not None
            else None,
        ),
    )


@router.get("/me", response_model=UserMeResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserMeResponse:
    """Return the authenticated user's account and dietary profile."""
    profile = db.get(UserProfile, current_user.id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found.",
        )
    return _serialize_user_me(current_user, profile)


@router.put("/profile", response_model=UserProfileResponse)
def update_profile(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Update only the authenticated user's own profile."""
    profile = db.get(UserProfile, current_user.id)
    if profile is None:
        profile = UserProfile(
            user_id=current_user.id,
            address=payload.address,
            city=payload.city or "Bengaluru",
            diet=payload.diet or "veg",
            allergens=payload.allergens or [],
            default_budget=payload.default_budget,
        )
        db.add(profile)
    else:
        if payload.address is not None:
            profile.address = payload.address
        if payload.city is not None:
            profile.city = payload.city
        if payload.diet is not None:
            profile.diet = payload.diet
        if payload.allergens is not None:
            profile.allergens = payload.allergens
        if payload.default_budget is not None:
            profile.default_budget = payload.default_budget

    db.commit()
    db.refresh(profile)

    return UserProfileResponse(
        address=profile.address,
        city=profile.city,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=list(profile.allergens or []),
        default_budget=float(profile.default_budget)
        if profile.default_budget is not None
        else None,
    )
