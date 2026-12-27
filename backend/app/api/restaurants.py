"""Restaurant discovery, details, and menu REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.restaurant import (
    RestaurantMenuResponse,
    RestaurantSearchResponse,
    RestaurantSummary,
)
from app.services import get_restaurant_by_id, get_restaurant_menu, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


def _parse_allergens(raw: str | None) -> list[str]:
    if not raw:
        return []
    return sorted({part.strip().lower() for part in raw.split(",") if part.strip()})


@router.get("", response_model=RestaurantSearchResponse)
def list_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    query: str | None = Query(default=None, description="Search dish name keywords, e.g. 'paneer biryani' or 'dosa'"),
    diet: str | None = Query(default=None, pattern="^(veg|jain|eggetarian|nonveg)$"),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude, e.g. 'peanut,dairy'"
    ),
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    include_closed: bool = Query(default=False),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    limit: int = Query(default=20, ge=1, le=120),
    db: Session = Depends(get_db),
) -> RestaurantSearchResponse:
    """Search restaurants and dishes with structured filters and distance-based ETA."""
    return search_restaurants(
        db,
        city=city,
        cuisine=cuisine,
        query=query,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=_parse_allergens(exclude_allergens),
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        min_rating=min_rating,
        open_only=not include_closed,
        user_lat=user_lat,
        user_lng=user_lng,
        limit=limit,
    )


@router.get("/{restaurant_id}", response_model=RestaurantSummary)
def get_restaurant(
    restaurant_id: str,
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
) -> RestaurantSummary:
    """Get structured details for a single restaurant."""
    result = get_restaurant_by_id(db, restaurant_id, user_lat=user_lat, user_lng=user_lng)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return result


@router.get("/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def get_menu(
    restaurant_id: str,
    diet: str | None = Query(default=None, pattern="^(veg|jain|eggetarian|nonveg)$"),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude, e.g. 'peanut,dairy'"
    ),
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    include_unavailable: bool = Query(default=False),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    """Return a restaurant's menu with filters and explicit orderability status."""
    result = get_restaurant_menu(
        db,
        restaurant_id,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=_parse_allergens(exclude_allergens),
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        available_only=not include_unavailable,
        user_lat=user_lat,
        user_lng=user_lng,
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return result
