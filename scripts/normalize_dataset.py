"""Normalize and validate twiggy_genie_v1 JSON files into dataset/processed/.

Preserves exact IDs (R001..R120, D0001..D3000) and checks every Phase 1 rule:
- Canonical lowercase allergen vocabulary
- Valid veg_type, spice_level (0..5), price_band (1..4), rating (0..5)
- Adds `is_available: true` to dishes (absent in raw v1)
- Foreign key integrity (every dish.restaurant_id exists in restaurants)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT_DIR / "dataset" / "raw" / "twiggy_genie_v1"
PROCESSED_DIR = ROOT_DIR / "dataset" / "processed"

CANONICAL_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
VALID_VEG_TYPES = {"veg", "egg", "nonveg"}


def normalize_restaurants(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    out: list[dict[str, Any]] = []

    for r in raw_rows:
        rid = str(r["id"]).strip()
        if rid in seen_ids:
            raise ValueError(f"Duplicate restaurant id: {rid}")
        seen_ids.add(rid)

        rating = float(r["rating"])
        price_band = int(r["price_band"])
        if not (0.0 <= rating <= 5.0):
            raise ValueError(f"Invalid rating for {rid}: {rating}")
        if not (1 <= price_band <= 4):
            raise ValueError(f"Invalid price_band for {rid}: {price_band}")

        out.append(
            {
                "id": rid,
                "name": str(r["name"]).strip(),
                "city": str(r["city"]).strip(),
                "cuisine": str(r["cuisine"]).strip(),
                "description": str(r.get("description", "")).strip(),
                "lat": float(r["lat"]),
                "lng": float(r["lng"]),
                "rating": rating,
                "open_hours": str(r["open_hours"]).strip(),
                "is_open": bool(r["is_open"]),
                "price_band": price_band,
            }
        )
    return out


def normalize_dishes(raw_rows: list[dict[str, Any]], valid_rest_ids: set[str]) -> list[dict[str, Any]]:
    seen_ids: set[str] = set()
    out: list[dict[str, Any]] = []

    for d in raw_rows:
        did = str(d["id"]).strip()
        if did in seen_ids:
            raise ValueError(f"Duplicate dish id: {did}")
        seen_ids.add(did)

        rid = str(d["restaurant_id"]).strip()
        if rid not in valid_rest_ids:
            raise ValueError(f"Orphan dish {did} references unknown restaurant_id: {rid}")

        veg_type = str(d["veg_type"]).strip().lower()
        if veg_type not in VALID_VEG_TYPES:
            raise ValueError(f"Invalid veg_type for {did}: {veg_type}")

        spice_level = int(d["spice_level"])
        if not (0 <= spice_level <= 5):
            raise ValueError(f"Invalid spice_level for {did}: {spice_level}")

        price = float(d["price"])
        prep_minutes = int(d["prep_minutes"])
        rating = float(d["rating"])
        if price < 0 or prep_minutes < 0 or not (0.0 <= rating <= 5.0):
            raise ValueError(f"Invalid numeric field for {did}: price={price}, prep={prep_minutes}, rating={rating}")

        raw_allergens = d.get("allergens") or []
        allergens = sorted({str(a).strip().lower() for a in raw_allergens if str(a).strip()})
        unknown = set(allergens) - CANONICAL_ALLERGENS
        if unknown:
            raise ValueError(f"Unknown allergen(s) for {did}: {sorted(unknown)}")

        out.append(
            {
                "id": did,
                "restaurant_id": rid,
                "name": str(d["name"]).strip(),
                "veg_type": veg_type,
                "jain_friendly": bool(d["jain_friendly"]),
                "spice_level": spice_level,
                "allergens": allergens,
                "price": price,
                "prep_minutes": prep_minutes,
                "rating": rating,
                "is_available": bool(d.get("is_available", True)),
            }
        )
    return out


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    raw_restaurants = json.loads((RAW_DIR / "restaurants.json").read_text(encoding="utf-8"))
    raw_dishes = json.loads((RAW_DIR / "dishes.json").read_text(encoding="utf-8"))

    restaurants = normalize_restaurants(raw_restaurants)
    valid_rest_ids = {r["id"] for r in restaurants}
    dishes = normalize_dishes(raw_dishes, valid_rest_ids)

    (PROCESSED_DIR / "restaurants_normalized.json").write_text(
        json.dumps(restaurants, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (PROCESSED_DIR / "dishes_normalized.json").write_text(
        json.dumps(dishes, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(f"Normalized {len(restaurants)} restaurants -> dataset/processed/restaurants_normalized.json")
    print(f"Normalized {len(dishes)} dishes -> dataset/processed/dishes_normalized.json")


if __name__ == "__main__":
    main()
