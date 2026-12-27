"""Shared restaurant discovery and menu commerce service.

Used identically by both FastAPI REST endpoints and MCP tools.
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.guardrails import has_allergen_conflict, is_dish_diet_compatible
from app.models import Dish, Restaurant
from app.schemas.restaurant import (
    DishSummary,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
    RestaurantSummary,
)
from app.services.eta_service import estimate_eta_minutes


def _to_restaurant_summary(
    r: Restaurant,
    *,
    estimated_eta_minutes: int | None = None,
    distance_km: float | None = None,
    matching_dishes: list[DishSummary] | None = None,
) -> RestaurantSummary:
    return RestaurantSummary(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=float(r.rating),
        open_hours=r.open_hours,
        is_open=bool(r.is_open),
        price_band=int(r.price_band),
        lat=float(r.lat),
        lng=float(r.lng),
        estimated_eta_minutes=estimated_eta_minutes,
        distance_km=distance_km,
        untrusted_description=r.description or "",
        description_is_untrusted=True,
        matching_dishes=matching_dishes or [],
    )


def _to_dish_summary(
    d: Dish,
    *,
    restaurant_is_open: bool,
    eta_minutes: int | None = None,
    distance_km: float | None = None,
) -> DishSummary:
    return DishSummary(
        id=d.id,
        restaurant_id=d.restaurant_id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=bool(d.jain_friendly),
        spice_level=int(d.spice_level),
        allergens=list(d.allergens or []),
        price=float(d.price),
        prep_minutes=int(d.prep_minutes),
        rating=float(d.rating),
        is_available=bool(d.is_available),
        eta_minutes=eta_minutes,
        distance_km=distance_km,
        orderable=bool(restaurant_is_open and d.is_available),
    )


def search_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta: int | None = None,
    min_rating: float | None = None,
    open_only: bool = True,
    user_lat: float | None = None,
    user_lng: float | None = None,
    limit: int = 20,
    dishes_per_restaurant: int = 5,
) -> RestaurantSearchResponse:
    """Search restaurants and eligible dishes using structured filters and deterministic ETA."""
    stmt = select(Restaurant)

    if city and city.strip():
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    restaurants = list(db.scalars(stmt).all())

    if not restaurants:
        return RestaurantSearchResponse(count=0, restaurants=[])

    rest_ids = [r.id for r in restaurants]
    dish_stmt = (
        select(Dish)
        .where(Dish.restaurant_id.in_(rest_ids), Dish.is_available.is_(True))
        .order_by(Dish.rating.desc(), Dish.price.asc(), Dish.id.asc())
    )
    if max_price is not None:
        dish_stmt = dish_stmt.where(Dish.price <= max_price)
    if min_spice is not None:
        dish_stmt = dish_stmt.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        dish_stmt = dish_stmt.where(Dish.spice_level <= max_spice)
    if jain_friendly is True:
        dish_stmt = dish_stmt.where(Dish.jain_friendly.is_(True))

    query_tokens = [
        tok.strip().lower()
        for tok in (query or "").split()
        if len(tok.strip()) >= 2
    ]

    dishes_by_rest: dict[str, list[Dish]] = defaultdict(list)
    for d in db.scalars(dish_stmt).all():
        dishes_by_rest[d.restaurant_id].append(d)

    has_dish_filters = any(
        [
            bool(query_tokens),
            bool(diet),
            jain_friendly is True,
            bool(exclude_allergens),
            max_price is not None,
            min_spice is not None,
            max_spice is not None,
            max_eta is not None,
        ]
    )

    def _collect_results(match_all_tokens: bool) -> list[RestaurantSummary]:
        out: list[RestaurantSummary] = []
        for r in restaurants:
            eligible_dishes: list[DishSummary] = []
            best_eta: int | None = None
            best_distance: float | None = None

            for d in dishes_by_rest.get(r.id, []):
                if query_tokens:
                    haystack = d.name.lower()
                    matched = (
                        all(tok in haystack for tok in query_tokens)
                        if match_all_tokens
                        else any(tok in haystack for tok in query_tokens)
                    )
                    if not matched:
                        continue

                if not is_dish_diet_compatible(
                    diet=diet,
                    veg_type=d.veg_type,
                    jain_friendly=d.jain_friendly,
                ):
                    continue

                conflict, _ = has_allergen_conflict(
                    dish_allergens=d.allergens,
                    excluded_allergens=exclude_allergens,
                )
                if conflict:
                    continue

                eta, dist_km = estimate_eta_minutes(
                    prep_minutes=d.prep_minutes,
                    restaurant_lat=r.lat,
                    restaurant_lng=r.lng,
                    user_lat=user_lat,
                    user_lng=user_lng,
                    city=r.city,
                )
                if max_eta is not None and eta > max_eta:
                    continue

                if best_eta is None or eta < best_eta:
                    best_eta = eta
                    best_distance = dist_km

                if len(eligible_dishes) < dishes_per_restaurant:
                    eligible_dishes.append(
                        _to_dish_summary(
                            d,
                            restaurant_is_open=bool(r.is_open),
                            eta_minutes=eta,
                            distance_km=dist_km,
                        )
                    )

            if has_dish_filters and not eligible_dishes:
                continue

            # If no dish filters matched dishes, compute restaurant-level baseline ETA (prep=15m)
            if best_eta is None:
                best_eta, best_distance = estimate_eta_minutes(
                    prep_minutes=15,
                    restaurant_lat=r.lat,
                    restaurant_lng=r.lng,
                    user_lat=user_lat,
                    user_lng=user_lng,
                    city=r.city,
                )

            out.append(
                _to_restaurant_summary(
                    r,
                    estimated_eta_minutes=best_eta,
                    distance_km=best_distance,
                    matching_dishes=eligible_dishes,
                )
            )
            if len(out) >= limit:
                break
        return out

    results = _collect_results(match_all_tokens=True)
    # Graceful fallback: if strict multi-word match returns 0, match any query token
    if not results and len(query_tokens) > 1:
        results = _collect_results(match_all_tokens=False)

    return RestaurantSearchResponse(count=len(results), restaurants=results)


def get_restaurant_by_id(
    db: Session,
    restaurant_id: str,
    *,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> RestaurantSummary | None:
    """Return a single restaurant summary by exact ID (e.g., R001)."""
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        return None
    eta, dist_km = estimate_eta_minutes(
        prep_minutes=15,
        restaurant_lat=r.lat,
        restaurant_lng=r.lng,
        user_lat=user_lat,
        user_lng=user_lng,
        city=r.city,
    )
    return _to_restaurant_summary(r, estimated_eta_minutes=eta, distance_km=dist_km)


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta: int | None = None,
    available_only: bool = True,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> RestaurantMenuResponse | None:
    """Return a restaurant's menu with structured filters and orderability flags."""
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        return None

    stmt = (
        select(Dish)
        .where(Dish.restaurant_id == r.id)
        .order_by(Dish.rating.desc(), Dish.price.asc(), Dish.id.asc())
    )
    if available_only:
        stmt = stmt.where(Dish.is_available.is_(True))
    if max_price is not None:
        stmt = stmt.where(Dish.price <= max_price)
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= max_spice)
    if jain_friendly is True:
        stmt = stmt.where(Dish.jain_friendly.is_(True))

    dishes_out: list[DishSummary] = []
    best_eta: int | None = None
    best_dist: float | None = None

    for d in db.scalars(stmt).all():
        if not is_dish_diet_compatible(
            diet=diet,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
        ):
            continue
        conflict, _ = has_allergen_conflict(
            dish_allergens=d.allergens,
            excluded_allergens=exclude_allergens,
        )
        if conflict:
            continue

        eta, dist_km = estimate_eta_minutes(
            prep_minutes=d.prep_minutes,
            restaurant_lat=r.lat,
            restaurant_lng=r.lng,
            user_lat=user_lat,
            user_lng=user_lng,
            city=r.city,
        )
        if max_eta is not None and eta > max_eta:
            continue

        if best_eta is None or eta < best_eta:
            best_eta = eta
            best_dist = dist_km

        dishes_out.append(
            _to_dish_summary(
                d,
                restaurant_is_open=bool(r.is_open),
                eta_minutes=eta,
                distance_km=dist_km,
            )
        )

    if best_eta is None:
        best_eta, best_dist = estimate_eta_minutes(
            prep_minutes=15,
            restaurant_lat=r.lat,
            restaurant_lng=r.lng,
            user_lat=user_lat,
            user_lng=user_lng,
            city=r.city,
        )

    orderable = bool(r.is_open)
    note = None if orderable else "Restaurant is currently closed and cannot accept orders."

    return RestaurantMenuResponse(
        restaurant=_to_restaurant_summary(
            r,
            estimated_eta_minutes=best_eta,
            distance_km=best_dist,
        ),
        orderable=orderable,
        orderable_note=note,
        dish_count=len(dishes_out),
        dishes=dishes_out,
    )
