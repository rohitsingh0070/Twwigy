"""Google OAuth sign-in and logout endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User, UserProfile
from app.schemas.auth import (
    AuthSessionResponse,
    GoogleAuthRequest,
    UserMeResponse,
    UserProfileResponse,
)
from app.security import (
    GoogleAuthError,
    create_mcp_bearer_token,
    create_session_token,
    verify_google_id_token,
)
from app.security.config import SESSION_COOKIE_NAME, is_production

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _to_user_me(user: User, profile: UserProfile) -> UserMeResponse:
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


@router.post("/google", response_model=AuthSessionResponse)
def google_sign_in(
    payload: GoogleAuthRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Verify Google ID token server-side, upsert user, and set HttpOnly cookie."""
    try:
        identity = verify_google_id_token(payload.id_token)
    except GoogleAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    user = db.scalar(select(User).where(User.google_id == identity.google_id))
    if user is None:
        user = db.scalar(select(User).where(User.email == identity.email))

    if user is None:
        user_id = str(uuid.uuid4())
        user = User(
            id=user_id,
            name=identity.name,
            email=identity.email,
            google_id=identity.google_id,
            is_eval=False,
        )
        profile = UserProfile(
            user_id=user_id,
            address=None,
            city="Bengaluru",
            diet="veg",
            allergens=[],
            default_budget=None,
        )
        db.add(user)
        db.add(profile)
        db.commit()
        db.refresh(user)
        db.refresh(profile)
    else:
        if user.google_id is None:
            user.google_id = identity.google_id
        user.name = identity.name
        profile = db.get(UserProfile, user.id)
        if profile is None:
            profile = UserProfile(
                user_id=user.id,
                address=None,
                city="Bengaluru",
                diet="veg",
                allergens=[],
                default_budget=None,
            )
            db.add(profile)
        db.commit()
        db.refresh(user)
        db.refresh(profile)

    session_token = create_session_token(user.id)
    bearer_token = create_mcp_bearer_token(user.id, is_eval=user.is_eval)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=is_production(),
        max_age=24 * 3600,
        path="/",
    )

    return AuthSessionResponse(
        user=_to_user_me(user, profile),
        token=bearer_token,
    )


import hashlib
import hmac
import secrets
from pydantic import BaseModel, Field

_PBKDF2_ITERS = 100_000


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERS)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), _PBKDF2_ITERS
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


class AccountLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class AccountRegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=6, max_length=200)
    confirm_password: str = Field(min_length=6, max_length=200)


@router.post("/register", response_model=AuthSessionResponse)
def register_account(
    payload: AccountRegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Create a real user account in Neon PostgreSQL and start a session."""
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address.",
        )

    if payload.password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password and Confirm Password do not match.",
        )

    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in instead.",
        )

    user_id = str(uuid.uuid4())
    user = User(
        id=user_id,
        name=payload.name.strip(),
        email=email,
        google_id=None,
        password_hash=_hash_password(payload.password),
        is_eval=False,
    )
    profile = UserProfile(
        user_id=user_id,
        address="Bengaluru Central",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget=None,
    )
    db.add(user)
    db.add(profile)
    db.commit()
    db.refresh(user)
    db.refresh(profile)

    # Do not auto-login on account creation; user must explicitly sign in.
    return AuthSessionResponse(user=_to_user_me(user, profile), token="")


@router.post("/login", response_model=AuthSessionResponse)
def login_account(
    payload: AccountLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Sign in an existing user by email and password from Neon PostgreSQL."""
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No account found with this email. Please create an account first.",
        )

    if not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account does not have a password set. Please sign in with Google.",
        )

    if not _verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password. Please try again.",
        )

    profile = db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(
            user_id=user.id,
            address="Bengaluru Central",
            city="Bengaluru",
            diet="veg",
            allergens=[],
            default_budget=None,
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)

    session_token = create_session_token(user.id)
    bearer_token = create_mcp_bearer_token(user.id, is_eval=user.is_eval)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=is_production(),
        max_age=24 * 3600,
        path="/",
    )
    return AuthSessionResponse(user=_to_user_me(user, profile), token=bearer_token)


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(response: Response) -> dict[str, str]:
    """Clear the HttpOnly browser session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}
