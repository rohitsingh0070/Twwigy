"""Phase 4 tests: guardrails, ETA model, restaurant search, and menu APIs on Neon DB."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.guardrails import has_allergen_conflict, is_dish_diet_compatible, is_dish_orderable  # noqa: E402
from app.main import app  # noqa: E402
from app.services.eta_service import estimate_eta_minutes  # noqa: E402

client = TestClient(app)


# -------- Unit tests: centralized guardrails --------

def test_diet_rules_jain_never_inferred_from_veg() -> None:
    assert is_dish_diet_compatible(diet="jain", veg_type="veg", jain_friendly=False) is False
    assert is_dish_diet_compatible(diet="jain", veg_type="veg", jain_friendly=True) is True
    assert is_dish_diet_compatible(diet="veg", veg_type="veg", jain_friendly=False) is True
    assert is_dish_diet_compatible(diet="veg", veg_type="egg", jain_friendly=False) is False
    assert is_dish_diet_compatible(diet="eggetarian", veg_type="egg", jain_friendly=False) is True
    assert is_dish_diet_compatible(diet="eggetarian", veg_type="nonveg", jain_friendly=False) is False
    assert is_dish_diet_compatible(diet="nonveg", veg_type="nonveg", jain_friendly=False) is True


def test_allergen_rules_fail_closed_on_missing_metadata() -> None:
    conflict, reason = has_allergen_conflict(dish_allergens=None, excluded_allergens=["peanut"])
    assert conflict is True
    assert "missing" in (reason or "").lower()

    conflict_ok, _ = has_allergen_conflict(dish_allergens=["dairy"], excluded_allergens=["peanut"])
    assert conflict_ok is False

    conflict_hit, hit_reason = has_allergen_conflict(
        dish_allergens=["peanut", "dairy"], excluded_allergens=["Peanut"]
    )
    assert conflict_hit is True
    assert "peanut" in (hit_reason or "").lower()


def test_closed_restaurant_not_orderable() -> None:
    allowed, reasons = is_dish_orderable(
        restaurant_is_open=False,
        dish_is_available=True,
        diet="veg",
        veg_type="veg",
    )
    assert allowed is False
    assert any("closed" in r.lower() for r in reasons)


def test_eta_model_deterministic() -> None:
    eta, dist_km = estimate_eta_minutes(
        prep_minutes=15,
        restaurant_lat=12.9716,
        restaurant_lng=77.5946,
        user_lat=12.9716,
        user_lng=77.5946,
    )
    assert dist_km == 0.0
    assert eta == 16  # prep_minutes + min 1 min travel

    eta_far, dist_far = estimate_eta_minutes(
        prep_minutes=10,
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        city="Bengaluru",
        avg_speed_kmh=24.0,
    )
    assert dist_far > 0
    assert eta_far > 10


# -------- Integration tests against Neon PostgreSQL --------

def test_search_restaurants_excludes_closed_by_default() -> None:
    open_res = client.get("/api/restaurants", params={"limit": 120})
    assert open_res.status_code == 200
    open_data = open_res.json()
    assert open_data["count"] == 111
    assert all(r["is_open"] is True for r in open_data["restaurants"])
    assert all(r["description_is_untrusted"] is True for r in open_data["restaurants"])
    assert "not live map routing" in open_data["eta_model"]

    all_res = client.get("/api/restaurants", params={"limit": 120, "include_closed": True})
    assert all_res.status_code == 200
    assert all_res.json()["count"] == 120


def test_search_filters_jain_allergen_price_spice_eta() -> None:
    res = client.get(
        "/api/restaurants",
        params={
            "city": "Bengaluru",
            "diet": "jain",
            "exclude_allergens": "peanut,dairy",
            "max_price": 350,
            "min_spice": 2,
            "max_eta": 45,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["count"] > 0
    for r in body["restaurants"]:
        assert r["city"] == "Bengaluru"
        assert r["is_open"] is True
        assert len(r["matching_dishes"]) > 0
        for d in r["matching_dishes"]:
            assert d["jain_friendly"] is True
            assert "peanut" not in d["allergens"]
            assert "dairy" not in d["allergens"]
            assert d["price"] <= 350
            assert d["spice_level"] >= 2
            assert d["eta_minutes"] <= 45


def test_get_restaurant_and_menu_r001() -> None:
    rest = client.get("/api/restaurants/R001")
    assert rest.status_code == 200
    assert rest.json()["id"] == "R001"
    assert rest.json()["description_is_untrusted"] is True

    menu = client.get("/api/restaurants/R001/menu")
    assert menu.status_code == 200
    body = menu.json()
    assert body["restaurant"]["id"] == "R001"
    assert body["dish_count"] == 25
    assert body["orderable"] is True
    assert all(d["restaurant_id"] == "R001" for d in body["dishes"])


def test_closed_restaurant_menu_marked_not_orderable() -> None:
    all_res = client.get("/api/restaurants", params={"limit": 120, "include_closed": True})
    closed = [r for r in all_res.json()["restaurants"] if not r["is_open"]]
    assert len(closed) == 9

    closed_id = closed[0]["id"]
    menu = client.get(f"/api/restaurants/{closed_id}/menu")
    assert menu.status_code == 200
    body = menu.json()
    assert body["orderable"] is False
    assert body["orderable_note"] is not None
    assert all(d["orderable"] is False for d in body["dishes"])


def test_unknown_restaurant_returns_404() -> None:
    assert client.get("/api/restaurants/R999").status_code == 404
    assert client.get("/api/restaurants/R999/menu").status_code == 404
