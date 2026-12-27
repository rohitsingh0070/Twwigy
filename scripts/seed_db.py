"""Idempotent seed script for Neon PostgreSQL (120 restaurants, 3,000 dishes).

Uses PostgreSQL `INSERT ... ON CONFLICT (id) DO UPDATE` so re-running never
creates duplicates. Run `python scripts/normalize_dataset.py` first if
dataset/processed/ files do not exist yet.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.models import Dish, Restaurant  # noqa: E402

PROCESSED_DIR = ROOT_DIR / "dataset" / "processed"
BATCH_SIZE = 250


def upsert_restaurants(session, rows: list[dict]) -> None:
    stmt = pg_insert(Restaurant).values(rows)
    update_cols = {
        col.name: getattr(stmt.excluded, col.name)
        for col in Restaurant.__table__.columns
        if col.name != "id"
    }
    session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))


def upsert_dishes(session, rows: list[dict]) -> None:
    for i in range(0, len(rows), BATCH_SIZE):
        chunk = rows[i : i + BATCH_SIZE]
        stmt = pg_insert(Dish).values(chunk)
        update_cols = {
            col.name: getattr(stmt.excluded, col.name)
            for col in Dish.__table__.columns
            if col.name != "id"
        }
        session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))


def main() -> None:
    rest_file = PROCESSED_DIR / "restaurants_normalized.json"
    dish_file = PROCESSED_DIR / "dishes_normalized.json"
    if not rest_file.exists() or not dish_file.exists():
        raise FileNotFoundError(
            "Processed dataset files not found. Run `python scripts/normalize_dataset.py` first."
        )

    restaurants = json.loads(rest_file.read_text(encoding="utf-8"))
    dishes = json.loads(dish_file.read_text(encoding="utf-8"))

    with SessionLocal() as session:
        upsert_restaurants(session, restaurants)
        upsert_dishes(session, dishes)
        session.commit()

        rest_count = session.scalar(select(func.count()).select_from(Restaurant))
        dish_count = session.scalar(select(func.count()).select_from(Dish))

    print(f"Seed complete (idempotent upsert) -> restaurants={rest_count}, dishes={dish_count}")


if __name__ == "__main__":
    main()
