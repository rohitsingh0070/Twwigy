"""Phase 5 tests: cart, preview, confirmation security, order lifecycle & SSE on Neon DB."""

from __future__ import annotations

import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Dish, OrderConfirmation, Restaurant, User  # noqa: E402
from app.services import advance_order_status  # noqa: E402

client = TestClient(app)


def _create_eval_user(diet: str = "nonveg", allergens: list[str] | None = None, city: str = "Bengaluru", budget: float | None = None) -> tuple[str, str]:
    payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
    if budget is not None:
        payload["budget"] = budget
    res = client.post("/api/eval/token", json=payload)
    assert res.status_code == 200
    token = res.json()["token"]
    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return me.json()["id"], token


def _find_dish_id(
    *,
    is_open: bool = True,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    with_allergen: str | None = None,
    without_allergen: str | None = None,
    exclude_rest_id: str | None = None,
    min_price: float | None = None,
) -> tuple[str, str]:
    with SessionLocal() as db:
        stmt = (
            select(Dish.id, Dish.restaurant_id, Dish.allergens)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.is_open.is_(is_open), Dish.is_available.is_(True))
        )
        if veg_type is not None:
            stmt = stmt.where(Dish.veg_type == veg_type)
        if jain_friendly is not None:
            stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
        if exclude_rest_id is not None:
            stmt = stmt.where(Dish.restaurant_id != exclude_rest_id)
        if min_price is not None:
            stmt = stmt.where(Dish.price >= min_price)
        for did, rid, allergens in db.execute(stmt).all():
            al = list(allergens or [])
            if with_allergen and with_allergen not in al:
                continue
            if without_allergen and without_allergen in al:
                continue
            return did, rid
    raise AssertionError("No matching dish found in Neon dataset for test.")


@pytest.fixture
def cleanup_users() -> list[str]:
    ids: list[str] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            for uid in ids:
                user = db.get(User, uid)
                if user is not None:
                    db.delete(user)
            db.commit()


def test_full_cart_checkout_lifecycle_and_replay_protection(cleanup_users: list[str]) -> None:
    uid_a, tok_a = _create_eval_user(diet="nonveg", allergens=[])
    uid_b, tok_b = _create_eval_user(diet="nonveg", allergens=[])
    cleanup_users.extend([uid_a, uid_b])

    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    dish_id, rest_id = _find_dish_id(is_open=True, veg_type="veg")

    # Add item
    add_res = client.post("/api/cart/items", headers=hdr_a, json={"dish_id": dish_id, "quantity": 1})
    assert add_res.status_code == 200
    cart = add_res.json()
    assert cart["restaurant_id"] == rest_id
    assert len(cart["items"]) == 1
    assert cart["total"] == round(cart["subtotal"] + cart["delivery_fee"] + cart["taxes"], 2)
    item_id = cart["items"][0]["id"]

    # Update quantity
    upd = client.patch(f"/api/cart/items/{item_id}", headers=hdr_a, json={"quantity": 2})
    assert upd.status_code == 200
    assert upd.json()["items"][0]["quantity"] == 2

    # Multi-restaurant conflict rejected
    other_dish, _ = _find_dish_id(is_open=True, exclude_rest_id=rest_id)
    conflict = client.post("/api/cart/items", headers=hdr_a, json={"dish_id": other_dish, "quantity": 1})
    assert conflict.status_code == 409

    # Preview order
    prev = client.post("/api/orders/preview", headers=hdr_a, json={})
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]

    # User B cannot use User A's confirmation_id
    steal = client.post("/api/orders", headers=hdr_b, json={"confirmation_id": conf_id})
    assert steal.status_code == 403

    # Place order with idempotency key
    placed = client.post(
        "/api/orders",
        headers=hdr_a,
        json={"confirmation_id": conf_id, "idempotency_key": f"idem-{uid_a}"},
    )
    assert placed.status_code == 200
    order_id = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"

    # Retrying with same idempotency_key returns existing order (no duplicate)
    retry_idem = client.post(
        "/api/orders",
        headers=hdr_a,
        json={"confirmation_id": conf_id, "idempotency_key": f"idem-{uid_a}"},
    )
    assert retry_idem.status_code == 200
    assert retry_idem.json()["id"] == order_id

    # Reusing confirmation_id without idempotency_key is rejected
    replay = client.post("/api/orders", headers=hdr_a, json={"confirmation_id": conf_id})
    assert replay.status_code == 409

    # User B cannot track or cancel User A's order
    assert client.get(f"/api/orders/{order_id}", headers=hdr_b).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=hdr_b).status_code == 404

    # Advance simulator through full lifecycle
    with SessionLocal() as db:
        for expected in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
            adv = advance_order_status(db, order_id=order_id)
            assert adv.status == expected

    # Cannot cancel once DELIVERED
    assert client.post(f"/api/orders/{order_id}/cancel", headers=hdr_a).status_code == 409

    # SSE snapshot endpoint returns current state
    sse = client.get(f"/api/orders/{order_id}/events", headers=hdr_a)
    assert sse.status_code == 200
    assert "event: order_status" in sse.text
    assert "DELIVERED" in sse.text


def test_guardrails_block_closed_allergen_and_non_jain(cleanup_users: list[str]) -> None:
    uid_jain, tok_jain = _create_eval_user(diet="jain", allergens=["peanut"])
    cleanup_users.append(uid_jain)
    hdr = {"Authorization": f"Bearer {tok_jain}"}

    # Closed restaurant dish rejected
    closed_dish, _ = _find_dish_id(is_open=False)
    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": closed_dish, "quantity": 1}).status_code == 400

    # Non-Jain veg dish rejected for Jain user
    non_jain_veg, _ = _find_dish_id(is_open=True, veg_type="veg", jain_friendly=False)
    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": non_jain_veg, "quantity": 1}).status_code == 400

    # Peanut dish rejected for peanut-allergic user
    peanut_jain, _ = _find_dish_id(is_open=True, jain_friendly=True, with_allergen="peanut")
    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": peanut_jain, "quantity": 1}).status_code == 400


def test_modified_cart_and_expired_confirmation_rejected(cleanup_users: list[str]) -> None:
    uid, tok = _create_eval_user(diet="nonveg")
    cleanup_users.append(uid)
    hdr = {"Authorization": f"Bearer {tok}"}

    dish_id, _ = _find_dish_id(is_open=True)
    add_res = client.post("/api/cart/items", headers=hdr, json={"dish_id": dish_id, "quantity": 1})
    item_id = add_res.json()["items"][0]["id"]

    # Preview then modify cart -> confirmation invalidated
    prev1 = client.post("/api/orders/preview", headers=hdr, json={}).json()["confirmation_id"]
    client.patch(f"/api/cart/items/{item_id}", headers=hdr, json={"quantity": 2})
    assert client.post("/api/orders", headers=hdr, json={"confirmation_id": prev1}).status_code == 409

    # Preview then expire token in DB -> rejected
    prev2 = client.post("/api/orders/preview", headers=hdr, json={}).json()["confirmation_id"]
    token_hash = hashlib.sha256(prev2.encode("utf-8")).hexdigest()
    with SessionLocal() as db:
        conf = db.scalar(select(OrderConfirmation).where(OrderConfirmation.token_hash == token_hash))
        assert conf is not None
        conf.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert client.post("/api/orders", headers=hdr, json={"confirmation_id": prev2}).status_code == 409


def test_high_value_order_requires_double_approval_and_cancel_rules(cleanup_users: list[str]) -> None:
    uid, tok = _create_eval_user(diet="nonveg")
    cleanup_users.append(uid)
    hdr = {"Authorization": f"Bearer {tok}"}

    expensive_dish, _ = _find_dish_id(is_open=True, min_price=300)
    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": expensive_dish, "quantity": 8}).status_code == 200

    prev = client.post("/api/orders/preview", headers=hdr, json={})
    assert prev.status_code == 200
    body = prev.json()
    assert body["total"] > 2000
    assert body["requires_high_value_approval"] is True

    # Without explicit secondary approval -> rejected
    assert (
        client.post(
            "/api/orders",
            headers=hdr,
            json={"confirmation_id": body["confirmation_id"], "high_value_confirmed": False},
        ).status_code
        == 409
    )

    # With explicit secondary approval -> succeeds
    ok = client.post(
        "/api/orders",
        headers=hdr,
        json={"confirmation_id": body["confirmation_id"], "high_value_confirmed": True},
    )
    assert ok.status_code == 200
    order_id = ok.json()["id"]

    # Cancel allowed while PLACED
    cancelled = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=hdr,
        json={"reason": "Changed my mind"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
