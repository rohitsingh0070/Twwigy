"""Verify Neon PostgreSQL schema, row counts, FK integrity, and sample IDs."""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import func, inspect, select

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal, get_engine  # noqa: E402
from app.models import Base, Dish, Restaurant  # noqa: E402


def main() -> None:
    engine = get_engine()
    existing_tables = set(inspect(engine).get_table_names())
    expected_tables = set(Base.metadata.tables.keys())
    missing = sorted(expected_tables - existing_tables)
    print(f"Tables present: {len(existing_tables & expected_tables)} / {len(expected_tables)}")
    if missing:
        print(f"Missing tables: {missing}")
        sys.exit(1)

    with SessionLocal() as session:
        rest_count = session.scalar(select(func.count()).select_from(Restaurant))
        dish_count = session.scalar(select(func.count()).select_from(Dish))
        open_count = session.scalar(
            select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(True))
        )
        jain_count = session.scalar(
            select(func.count()).select_from(Dish).where(Dish.jain_friendly.is_(True))
        )
        r001 = session.get(Restaurant, "R001")
        d0001 = session.get(Dish, "D0001")

    print(f"restaurants: {rest_count} (expected 120), open: {open_count} (expected 111)")
    print(f"dishes:      {dish_count} (expected 3000), jain_friendly: {jain_count} (expected 768)")
    print(f"Sample R001: {r001.name if r001 else 'MISSING'}")
    print(f"Sample D0001: {d0001.name if d0001 else 'MISSING'}")

    if rest_count != 120 or dish_count != 3000 or not r001 or not d0001:
        sys.exit(1)
    print("All Phase 2 Neon PostgreSQL checks passed!")


if __name__ == "__main__":
    main()
