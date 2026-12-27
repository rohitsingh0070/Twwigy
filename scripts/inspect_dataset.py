"""Reusable dataset inspection script for Twiggy Genie (Phase 1).

Inspects all JSON and CSV files under dataset/raw/twiggy_genie_v1/ and prints:
- Record counts and field names/types
- Null/empty counts per field
- Duplicate ID checks
- Foreign-key integrity (dishes.restaurant_id -> restaurants.id)
- Value distributions for categorical/boolean/numeric fields
- Sample records
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DATASET_DIR = Path(__file__).resolve().parent.parent / "dataset" / "raw" / "twiggy_genie_v1"


def inspect_records(name: str, rows: list[dict[str, Any]], id_field: str | None = None) -> None:
    print(f"\n{'=' * 70}")
    print(f"FILE: {name}  |  ROWS: {len(rows)}")
    print(f"{'=' * 70}")
    if not rows:
        print("  (empty)")
        return

    keys: list[str] = list(dict.fromkeys(k for r in rows for k in r.keys()))
    print(f"Fields ({len(keys)}): {keys}")

    types_by_key: dict[str, set[str]] = defaultdict(set)
    nulls_by_key: dict[str, int] = defaultdict(int)
    empties_by_key: dict[str, int] = defaultdict(int)

    for r in rows:
        for k in keys:
            v = r.get(k)
            if v is None:
                nulls_by_key[k] += 1
                types_by_key[k].add("None")
            else:
                types_by_key[k].add(type(v).__name__)
                if v == "" or v == [] or v == {}:
                    empties_by_key[k] += 1

    print("\nField summary (type | nulls | empty):")
    for k in keys:
        t = ", ".join(sorted(types_by_key[k]))
        print(f"  - {k:22s} | {t:20s} | nulls={nulls_by_key[k]:4d} | empty={empties_by_key[k]:4d}")

    if id_field and id_field in keys:
        ids = [r.get(id_field) for r in rows]
        dups = [i for i, c in Counter(ids).items() if c > 1]
        print(f"\nUnique {id_field}: {len(set(ids))} / {len(ids)} (duplicates: {len(dups)})")

    print("\nSample record [0]:")
    print(json.dumps(rows[0], indent=2, ensure_ascii=False))


def summarize_distributions(restaurants: list[dict[str, Any]], dishes: list[dict[str, Any]]) -> None:
    print(f"\n{'=' * 70}")
    print("DISTRIBUTIONS & RELATIONSHIPS")
    print(f"{'=' * 70}")

    rest_ids = {r["id"] for r in restaurants if "id" in r}
    dish_rest_ids = {d.get("restaurant_id") for d in dishes}
    orphan_rest_ids = dish_rest_ids - rest_ids
    rests_without_dishes = rest_ids - dish_rest_ids

    print(f"FK check (dishes.restaurant_id -> restaurants.id):")
    print(f"  - Orphan dish restaurant_ids: {len(orphan_rest_ids)} {sorted(orphan_rest_ids)[:5]}")
    print(f"  - Restaurants with 0 dishes:  {len(rests_without_dishes)}")

    # Count dishes per restaurant
    per_rest = Counter(d.get("restaurant_id") for d in dishes)
    if per_rest:
        print(f"  - Dishes per restaurant: min={min(per_rest.values())}, max={max(per_rest.values())}")

    for field in ["city", "cuisine", "is_open"]:
        if restaurants and field in restaurants[0]:
            vals = Counter(str(r.get(field)) for r in restaurants)
            print(f"\nrestaurants.{field} ({len(vals)} distinct): {dict(vals.most_common(15))}")

    for field in ["is_veg", "is_jain", "is_eggetarian", "spice_level", "is_available", "diet", "category"]:
        if dishes and field in dishes[0]:
            vals = Counter(str(d.get(field)) for d in dishes)
            print(f"\ndishes.{field} ({len(vals)} distinct): {dict(vals.most_common(15))}")

    # Check allergens field
    if dishes and "allergens" in dishes[0]:
        allergen_counts: Counter[str] = Counter()
        for d in dishes:
            al = d.get("allergens")
            if isinstance(al, list):
                if not al:
                    allergen_counts["<empty_list>"] += 1
                for item in al:
                    allergen_counts[str(item)] += 1
            else:
                allergen_counts[repr(al)] += 1
        print(f"\ndishes.allergens vocab ({len(allergen_counts)}): {dict(allergen_counts.most_common())}")

    # Numeric ranges
    for tbl_name, tbl, num_fields in [
        ("restaurants", restaurants, ["rating", "latitude", "longitude", "lat", "lng", "lon", "delivery_fee", "avg_prep_time"]),
        ("dishes", dishes, ["price", "prep_time", "prep_time_min", "prep_time_mins", "spice", "rating"]),
    ]:
        for f in num_fields:
            if tbl and f in tbl[0]:
                nums = [r[f] for r in tbl if isinstance(r.get(f), (int, float))]
                if nums:
                    print(f"\n{tbl_name}.{f}: min={min(nums)}, max={max(nums)}, avg={sum(nums)/len(nums):.2f}")


def main() -> None:
    if not DATASET_DIR.exists():
        raise FileNotFoundError(f"Dataset directory not found: {DATASET_DIR}")

    restaurants_json = json.loads((DATASET_DIR / "restaurants.json").read_text(encoding="utf-8"))
    dishes_json = json.loads((DATASET_DIR / "dishes.json").read_text(encoding="utf-8"))
    intents_json = json.loads((DATASET_DIR / "intents.json").read_text(encoding="utf-8"))

    inspect_records("restaurants.json", restaurants_json, id_field="id")
    inspect_records("dishes.json", dishes_json, id_field="id")
    if isinstance(intents_json, list):
        inspect_records("intents.json", intents_json, id_field="id")
    else:
        print("\nintents.json top-level keys:", list(intents_json.keys()))

    with (DATASET_DIR / "restaurants.csv").open(encoding="utf-8") as f:
        restaurants_csv = list(csv.DictReader(f))
    with (DATASET_DIR / "dishes.csv").open(encoding="utf-8") as f:
        dishes_csv = list(csv.DictReader(f))

    inspect_records("restaurants.csv", restaurants_csv, id_field="id")
    inspect_records("dishes.csv", dishes_csv, id_field="id")

    print(
        f"\nJSON vs CSV row counts -> restaurants: {len(restaurants_json)} vs {len(restaurants_csv)}, "
        f"dishes: {len(dishes_json)} vs {len(dishes_csv)}"
    )

    summarize_distributions(restaurants_json, dishes_json)


if __name__ == "__main__":
    main()
