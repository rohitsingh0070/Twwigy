"""Request/response schemas for authentication, eval tokens, and profiles."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ALLOWED_DIETS = ("veg", "jain", "eggetarian", "nonveg")
DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


def _normalize_allergens(value: list[str] | None) -> list[str]:
    if not value:
        return []
    return sorted({item.strip().lower() for item in value if item and item.strip()})


class EvalTokenRequest(BaseModel):
    """Exact contract for POST /api/eval/token."""

    diet: DietType
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1, max_length=100)
    budget: Decimal | None = Field(default=None, gt=0)
    address: str | None = Field(default=None, max_length=500)
    name: str | None = Field(default=None, max_length=200)

    @field_validator("diet", mode="before")
    @classmethod
    def lowercase_diet(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("city")
    @classmethod
    def strip_city(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("city must not be empty.")
        return s

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, v: list[str]) -> list[str]:
        return _normalize_allergens(v)


class EvalTokenResponse(BaseModel):
    """Exact response contract for POST /api/eval/token."""

    token: str


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=1)


class UserProfileResponse(BaseModel):
    address: str | None = None
    city: str
    diet: DietType
    allergens: list[str]
    default_budget: float | None = None


class UserMeResponse(BaseModel):
    id: str
    name: str
    email: str
    is_eval: bool
    profile: UserProfileResponse


class AuthSessionResponse(BaseModel):
    user: UserMeResponse
    token: str


class UserProfileUpdateRequest(BaseModel):
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=1, max_length=100)
    diet: DietType | None = None
    allergens: list[str] | None = None
    default_budget: Decimal | None = Field(default=None, gt=0)

    @field_validator("diet", mode="before")
    @classmethod
    def lowercase_diet(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("city")
    @classmethod
    def strip_city(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("city must not be empty.")
        return s

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return _normalize_allergens(v)
