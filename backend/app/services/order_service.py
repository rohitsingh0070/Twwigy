"""Shared order preview, confirmation, checkout, tracking, cancellation & simulator service."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.guardrails import is_dish_orderable
from app.models import (
    Cart,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
    UserProfile,
)
from app.schemas.commerce import (
    CartItemResponse,
    OrderItemResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatusHistoryResponse,
)
from app.services.cart_service import (
    HIGH_VALUE_THRESHOLD,
    _money,
    compute_cart_hash,
    compute_totals,
)
from app.services.errors import CommerceError
from app.services.eta_service import estimate_eta_minutes

CONFIRMATION_TTL_MINUTES = 5
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}
STATUS_SEQUENCE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def _hash_confirmation_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _serialize_order(order: Order) -> OrderResponse:
    items = [
        OrderItemResponse(
            id=oi.id,
            dish_id=oi.dish_id,
            dish_name_snapshot=oi.dish_name_snapshot,
            quantity=oi.quantity,
            unit_price_snapshot=float(oi.unit_price_snapshot),
            line_total=float(_money(Decimal(str(oi.unit_price_snapshot)) * oi.quantity)),
        )
        for oi in sorted(order.items, key=lambda x: x.dish_id)
    ]
    history = [
        OrderStatusHistoryResponse(status=h.status, changed_at=h.changed_at)
        for h in sorted(order.status_history, key=lambda x: x.changed_at)
    ]
    return OrderResponse(
        id=order.id,
        status=order.status,
        subtotal=float(order.subtotal),
        delivery_fee=float(order.delivery_fee),
        taxes=float(order.taxes),
        total=float(order.total),
        address_snapshot=order.address_snapshot,
        cancel_reason=order.cancel_reason,
        created_at=order.created_at,
        items=items,
        status_history=history,
    )


def _validate_cart_snapshot(
    db: Session,
    cart: Cart,
    profile: UserProfile | None,
    *,
    enforce_budget: bool = True,
) -> tuple[
    list[CartItemResponse],
    list[tuple[str, str, int, Decimal]],
    Restaurant,
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    int,
    str,
]:
    """Re-fetch dishes & restaurant from DB and re-validate every guardrail."""
    if not cart.items:
        raise CommerceError("Cart is empty.", status_code=400, code="empty_cart")

    diet = profile.diet if profile else None
    excluded_allergens = list(profile.allergens or []) if profile else []

    dish_ids = [ci.dish_id for ci in cart.items]
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
    rest_ids = {d.restaurant_id for d in dishes.values()}
    restaurants = {
        r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()
    }

    if len(restaurants) != 1:
        raise CommerceError(
            "Cart must contain items from exactly one open restaurant.",
            status_code=409,
            code="multi_restaurant_conflict",
        )
    restaurant = next(iter(restaurants.values()))

    items_out: list[CartItemResponse] = []
    snapshot_rows: list[tuple[str, str, int, Decimal]] = []
    hash_rows: list[tuple[str, int, Decimal]] = []
    subtotal = Decimal("0.00")
    max_prep = 0

    for ci in sorted(cart.items, key=lambda x: x.dish_id):
        dish = dishes.get(ci.dish_id)
        if dish is None:
            raise CommerceError(
                f"Dish '{ci.dish_id}' is no longer available.",
                status_code=400,
                code="dish_not_found",
            )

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
                f"Dish '{dish.name}' failed validation: " + " ".join(reasons),
                status_code=400,
                code="guardrail_violation",
            )

        unit_price = _money(Decimal(str(dish.price)))
        line_total = _money(unit_price * ci.quantity)
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes

        items_out.append(
            CartItemResponse(
                id=ci.id,
                dish_id=dish.id,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=bool(dish.jain_friendly),
                allergens=list(dish.allergens or []),
                quantity=ci.quantity,
                unit_price=float(unit_price),
                line_total=float(line_total),
            )
        )
        snapshot_rows.append((dish.id, dish.name, ci.quantity, unit_price))
        hash_rows.append((dish.id, ci.quantity, unit_price))

    sub, fee, taxes, total = compute_totals(subtotal)

    if enforce_budget and profile and profile.default_budget is not None:
        budget = _money(Decimal(str(profile.default_budget)))
        if total > budget:
            raise CommerceError(
                f"Order total ₹{total} exceeds your default budget of ₹{budget}.",
                status_code=400,
                code="budget_exceeded",
            )

    eta, _ = estimate_eta_minutes(
        prep_minutes=max_prep,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        city=profile.city if profile else restaurant.city,
    )
    cart_hash = compute_cart_hash(hash_rows)
    return items_out, snapshot_rows, restaurant, sub, fee, taxes, total, eta, cart_hash


def preview_order(
    db: Session,
    *,
    user_id: str,
    cart_id: str | None = None,
) -> OrderPreviewResponse:
    """Validate cart and issue a short-lived, single-use, cart-bound confirmation ID."""
    stmt = (
        select(Cart)
        .options(selectinload(Cart.items))
        .where(Cart.user_id == user_id, Cart.status == "active")
    )
    if cart_id is not None:
        stmt = stmt.where(Cart.id == cart_id)

    cart = db.scalar(stmt)
    if cart is None:
        raise CommerceError("Active cart not found.", status_code=404, code="cart_not_found")

    profile = db.get(UserProfile, user_id)
    items_out, _, restaurant, sub, fee, taxes, total, eta, cart_hash = _validate_cart_snapshot(
        db, cart, profile, enforce_budget=True
    )

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_confirmation_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
    requires_high_value = total > HIGH_VALUE_THRESHOLD

    confirmation = OrderConfirmation(
        token_hash=token_hash,
        user_id=user_id,
        cart_id=cart.id,
        cart_hash=cart_hash,
        cart_version=cart.version,
        total_snapshot=total,
        requires_high_value_approval=requires_high_value,
        high_value_confirmed=False,
        expires_at=expires_at,
        used_at=None,
    )
    db.add(confirmation)
    db.commit()

    approval_msg = (
        f"Total ₹{total} exceeds ₹2,000. Explicit secondary approval (high_value_confirmed=true) is required to place this order."
        if requires_high_value
        else "Please review and explicitly approve this preview to place your order."
    )

    return OrderPreviewResponse(
        confirmation_id=raw_token,
        expires_at=expires_at,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=items_out,
        subtotal=float(sub),
        delivery_fee=float(fee),
        taxes=float(taxes),
        total=float(total),
        estimated_eta_minutes=eta,
        requires_high_value_approval=requires_high_value,
        approval_message=approval_msg,
    )


def place_order(
    db: Session,
    *,
    user_id: str,
    confirmation_id: str,
    high_value_confirmed: bool = False,
    idempotency_key: str | None = None,
) -> OrderResponse:
    """Atomically verify & consume confirmation, re-validate guardrails, and create order."""
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            "A valid confirmation_id from preview_order is required.",
            status_code=400,
            code="missing_confirmation",
        )

    # Idempotency check scoped strictly to authenticated user
    if idempotency_key:
        existing = db.scalar(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.status_history))
            .where(Order.idempotency_key == idempotency_key, Order.user_id == user_id)
        )
        if existing is not None:
            return _serialize_order(existing)

    token_hash = _hash_confirmation_token(confirmation_id.strip())
    confirmation = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token_hash == token_hash)
        .with_for_update()
    )

    if confirmation is None or confirmation.user_id != user_id:
        raise CommerceError(
            "Invalid confirmation_id.",
            status_code=403,
            code="invalid_confirmation",
        )

    if confirmation.used_at is not None:
        raise CommerceError(
            "This confirmation_id has already been used.",
            status_code=409,
            code="confirmation_reused",
        )

    now = datetime.now(timezone.utc)
    expires = confirmation.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now:
        raise CommerceError(
            "This confirmation_id has expired. Please run preview_order again.",
            status_code=409,
            code="confirmation_expired",
        )

    cart = db.scalar(
        select(Cart)
        .options(selectinload(Cart.items))
        .where(Cart.id == confirmation.cart_id, Cart.user_id == user_id)
        .with_for_update()
    )
    if cart is None or cart.status != "active":
        raise CommerceError(
            "Associated cart is no longer active.",
            status_code=409,
            code="cart_inactive",
        )

    if cart.version != confirmation.cart_version:
        raise CommerceError(
            "Cart was modified after preview. Please run preview_order again.",
            status_code=409,
            code="cart_modified",
        )

    profile = db.get(UserProfile, user_id)
    _, snapshot_rows, _, sub, fee, taxes, total, _, current_hash = _validate_cart_snapshot(
        db, cart, profile, enforce_budget=True
    )

    if current_hash != confirmation.cart_hash:
        raise CommerceError(
            "Cart items or prices changed since preview. Please run preview_order again.",
            status_code=409,
            code="cart_hash_mismatch",
        )

    if (confirmation.requires_high_value_approval or total > HIGH_VALUE_THRESHOLD) and not high_value_confirmed:
        raise CommerceError(
            f"Order total ₹{total} exceeds ₹2,000. Explicit secondary approval is required.",
            status_code=409,
            code="high_value_approval_required",
        )

    # Consume confirmation & create order atomically in one transaction
    confirmation.used_at = now
    if high_value_confirmed:
        confirmation.high_value_confirmed = True

    order = Order(
        user_id=user_id,
        cart_id=cart.id,
        status="PLACED",
        subtotal=sub,
        delivery_fee=fee,
        taxes=taxes,
        total=total,
        address_snapshot=(profile.address or f"{profile.city} Central") if profile else "",
        high_value_approved_at=now if (total > HIGH_VALUE_THRESHOLD and high_value_confirmed) else None,
        idempotency_key=idempotency_key,
    )
    db.add(order)
    db.flush()

    for dish_id, dish_name, qty, unit_price in snapshot_rows:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish_id,
                dish_name_snapshot=dish_name,
                quantity=qty,
                unit_price_snapshot=unit_price,
            )
        )

    db.add(OrderStatusHistory(order_id=order.id, status="PLACED", changed_at=now))
    cart.status = "ordered"
    db.commit()

    created = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order.id)
    )
    assert created is not None
    return _serialize_order(created)


def track_order(db: Session, *, user_id: str, order_id: str) -> OrderResponse:
    """Return order details and history only if the order belongs to the authenticated user."""
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order_id, Order.user_id == user_id)
    )
    if order is None:
        raise CommerceError("Order not found.", status_code=404, code="order_not_found")
    return _serialize_order(order)


def list_orders(db: Session, *, user_id: str) -> list[OrderResponse]:
    """List orders scoped to the authenticated user, newest first."""
    orders = db.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    ).all()
    return [_serialize_order(o) for o in orders]


def cancel_order(
    db: Session,
    *,
    user_id: str,
    order_id: str,
    reason: str | None = None,
) -> OrderResponse:
    """Cancel an authenticated user's order if it is in PLACED or ACCEPTED state."""
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order_id, Order.user_id == user_id)
        .with_for_update()
    )
    if order is None:
        raise CommerceError("Order not found.", status_code=404, code="order_not_found")

    if order.status not in CANCELLABLE_STATUSES:
        raise CommerceError(
            f"Order cannot be cancelled once it is in '{order.status}' state.",
            status_code=409,
            code="not_cancellable",
        )

    now = datetime.now(timezone.utc)
    order.status = "CANCELLED"
    order.cancel_reason = (reason or "").strip() or None
    db.add(OrderStatusHistory(order_id=order.id, status="CANCELLED", changed_at=now))
    db.commit()

    refreshed = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order.id)
    )
    assert refreshed is not None
    return _serialize_order(refreshed)


def advance_order_status(db: Session, *, order_id: str) -> OrderResponse:
    """Simulator helper: advance PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order_id)
        .with_for_update()
    )
    if order is None:
        raise CommerceError("Order not found.", status_code=404, code="order_not_found")

    if order.status == "CANCELLED" or order.status == "DELIVERED":
        return _serialize_order(order)

    idx = STATUS_SEQUENCE.index(order.status)
    next_status = STATUS_SEQUENCE[idx + 1]
    now = datetime.now(timezone.utc)
    order.status = next_status
    db.add(OrderStatusHistory(order_id=order.id, status=next_status, changed_at=now))
    db.commit()

    refreshed = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_history))
        .where(Order.id == order.id)
    )
    assert refreshed is not None
    return _serialize_order(refreshed)
