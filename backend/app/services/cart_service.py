"""Shared cart commerce service with server-side pricing and guardrails.

Multi-cart policy:
- At most one active cart per authenticated user (enforced in PostgreSQL by partial unique index).
- Single restaurant per active cart: attempting to add a dish from a different restaurant
  returns a 409 Conflict instructing the user to remove existing items first.
- Every mutation increments `cart.version`, invalidating any prior order confirmation.
"""

from __future__ import annotations

import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.guardrails import is_dish_orderable
from app.models import Cart, CartItem, Dish, Restaurant, UserProfile
from app.schemas.commerce import CartItemResponse, CartResponse
from app.services.errors import CommerceError
from app.services.eta_service import estimate_eta_minutes

DELIVERY_FEE = Decimal("40.00")
TAX_RATE = Decimal("0.05")
HIGH_VALUE_THRESHOLD = Decimal("2000.00")


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_totals(subtotal: Decimal) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Return (subtotal, delivery_fee, taxes, total) calculated strictly on the server."""
    if subtotal <= 0:
        zero = Decimal("0.00")
        return zero, zero, zero, zero
    sub = _money(subtotal)
    fee = DELIVERY_FEE
    taxes = _money(sub * TAX_RATE)
    total = _money(sub + fee + taxes)
    return sub, fee, taxes, total


def compute_cart_hash(cart_items: list[tuple[str, int, Decimal]]) -> str:
    """Deterministic SHA-256 hash binding confirmation IDs to exact cart contents & prices."""
    canonical = [
        {"dish_id": dish_id, "qty": qty, "unit_price": str(_money(price))}
        for dish_id, qty, price in sorted(cart_items, key=lambda row: row[0])
    ]
    raw = json.dumps(canonical, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_active_cart(db: Session, user_id: str, *, for_update: bool = False) -> Cart | None:
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items))
        .where(Cart.user_id == user_id, Cart.status == "active")
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _build_cart_response(db: Session, cart: Cart | None, profile: UserProfile | None) -> CartResponse:
    if cart is None or not cart.items:
        return CartResponse(
            id=cart.id if cart else None,
            status=cart.status if cart else "active",
            version=cart.version if cart else 0,
        )

    dish_ids = [item.dish_id for item in cart.items]
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
    rest_ids = {d.restaurant_id for d in dishes.values()}
    restaurants = {
        r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()
    }

    items_out: list[CartItemResponse] = []
    subtotal = Decimal("0.00")
    max_prep = 0
    rest_ref: Restaurant | None = None

    for item in sorted(cart.items, key=lambda i: i.dish_id):
        dish = dishes.get(item.dish_id)
        if dish is None:
            continue
        rest = restaurants.get(dish.restaurant_id)
        if rest is None:
            continue
        rest_ref = rest
        # Always compute with authoritative DB price
        unit_price = _money(Decimal(str(dish.price)))
        line_total = _money(unit_price * item.quantity)
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes

        items_out.append(
            CartItemResponse(
                id=item.id,
                dish_id=dish.id,
                restaurant_id=rest.id,
                restaurant_name=rest.name,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=bool(dish.jain_friendly),
                allergens=list(dish.allergens or []),
                quantity=item.quantity,
                unit_price=float(unit_price),
                line_total=float(line_total),
            )
        )

    sub, fee, taxes, total = compute_totals(subtotal)
    eta: int | None = None
    if rest_ref is not None and items_out:
        eta, _ = estimate_eta_minutes(
            prep_minutes=max_prep,
            restaurant_lat=rest_ref.lat,
            restaurant_lng=rest_ref.lng,
            city=profile.city if profile else rest_ref.city,
        )

    return CartResponse(
        id=cart.id,
        status=cart.status,
        version=cart.version,
        restaurant_id=rest_ref.id if rest_ref else None,
        restaurant_name=rest_ref.name if rest_ref else None,
        items=items_out,
        subtotal=float(sub),
        delivery_fee=float(fee),
        taxes=float(taxes),
        total=float(total),
        estimated_eta_minutes=eta,
        requires_high_value_approval=(total > HIGH_VALUE_THRESHOLD),
    )


def view_cart(db: Session, *, user_id: str) -> CartResponse:
    """Return only the authenticated user's active cart with server-calculated totals."""
    profile = db.get(UserProfile, user_id)
    cart = _get_active_cart(db, user_id)
    return _build_cart_response(db, cart, profile)


def add_to_cart(
    db: Session,
    *,
    user_id: str,
    dish_id: str,
    quantity: int = 1,
) -> CartResponse:
    """Validate dish via guardrails and add/increment in the user's active cart."""
    if quantity <= 0:
        raise CommerceError("Quantity must be at least 1.", status_code=422, code="invalid_quantity")

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError(f"Dish '{dish_id}' not found.", status_code=404, code="dish_not_found")

    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CommerceError("Restaurant not found for dish.", status_code=404, code="restaurant_not_found")

    profile = db.get(UserProfile, user_id)
    diet = profile.diet if profile else None
    excluded_allergens = list(profile.allergens or []) if profile else []

    allowed, reasons = is_dish_orderable(
        restaurant_is_open=bool(restaurant.is_open),
        dish_is_available=bool(dish.is_available),
        diet=diet,
        veg_type=dish.veg_type,
        jain_friendly=bool(dish.jain_friendly),
        dish_allergens=dish.allergens,
        excluded_allergens=excluded_allergens,
    )
    if not allowed:
        raise CommerceError(
            "Dish cannot be added to cart: " + " ".join(reasons),
            status_code=400,
            code="guardrail_violation",
        )

    cart = _get_active_cart(db, user_id, for_update=True)
    if cart is None:
        cart = Cart(user_id=user_id, status="active", version=1)
        db.add(cart)
        db.flush()
    elif cart.items:
        existing_dish_ids = [ci.dish_id for ci in cart.items]
        first_dish = db.get(Dish, existing_dish_ids[0])
        if first_dish is not None and first_dish.restaurant_id != dish.restaurant_id:
            raise CommerceError(
                "Your active cart already contains items from another restaurant. "
                "Remove existing items before adding dishes from a different restaurant.",
                status_code=409,
                code="multi_restaurant_conflict",
            )

    db_price = _money(Decimal(str(dish.price)))
    existing_item = next((ci for ci in cart.items if ci.dish_id == dish.id), None)
    if existing_item is not None:
        existing_item.quantity += quantity
        existing_item.unit_price_snapshot = db_price
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                unit_price_snapshot=db_price,
            )
        )

    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, cart, profile)


def update_cart_item(
    db: Session,
    *,
    user_id: str,
    item_id: str,
    quantity: int,
) -> CartResponse:
    """Update item quantity inside the authenticated user's active cart."""
    if quantity <= 0:
        raise CommerceError("Quantity must be at least 1.", status_code=422, code="invalid_quantity")

    cart = _get_active_cart(db, user_id, for_update=True)
    if cart is None:
        raise CommerceError("Cart item not found.", status_code=404, code="item_not_found")

    item = next((ci for ci in cart.items if ci.id == item_id), None)
    if item is None:
        raise CommerceError("Cart item not found.", status_code=404, code="item_not_found")

    dish = db.get(Dish, item.dish_id)
    if dish is not None:
        item.unit_price_snapshot = _money(Decimal(str(dish.price)))
    item.quantity = quantity
    cart.version += 1

    db.commit()
    db.refresh(cart)
    profile = db.get(UserProfile, user_id)
    return _build_cart_response(db, cart, profile)


def remove_cart_item(
    db: Session,
    *,
    user_id: str,
    item_id: str,
) -> CartResponse:
    """Remove an item from the authenticated user's active cart."""
    cart = _get_active_cart(db, user_id, for_update=True)
    if cart is None:
        raise CommerceError("Cart item not found.", status_code=404, code="item_not_found")

    item = next((ci for ci in cart.items if ci.id == item_id), None)
    if item is None:
        raise CommerceError("Cart item not found.", status_code=404, code="item_not_found")

    db.delete(item)
    cart.version += 1
    db.commit()
    db.refresh(cart)
    profile = db.get(UserProfile, user_id)
    return _build_cart_response(db, cart, profile)
