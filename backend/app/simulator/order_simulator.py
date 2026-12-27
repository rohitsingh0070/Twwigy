"""Background order lifecycle simulator backed by Neon PostgreSQL.

Default per-stage progression schedule:
  PLACED           -> (10s)  -> ACCEPTED
  ACCEPTED         -> (2m)   -> PREPARING
  PREPARING        -> (3m)   -> OUT_FOR_DELIVERY
  OUT_FOR_DELIVERY -> (3m)   -> DELIVERED

Every transition is persisted in `order_status_history`.
Stops immediately if the order is CANCELLED or reaches DELIVERED.
Set `ORDER_SIMULATOR_STEP_SEC` in `.env` to override all stage delays for testing.
"""

from __future__ import annotations

import logging
import os
import time

from app.database.session import SessionLocal
from app.services.order_service import STATUS_SEQUENCE, advance_order_status

logger = logging.getLogger(__name__)

# Exact per-stage delay (seconds) before advancing to the next status
STAGE_DELAYS_SECONDS: dict[str, float] = {
    "PLACED": 10.0,            # 10 seconds
    "ACCEPTED": 120.0,         # 2 minutes
    "PREPARING": 180.0,        # 3 minutes
    "OUT_FOR_DELIVERY": 180.0, # 3 minutes
}


def get_step_interval_seconds(current_status: str = "PLACED") -> float:
    raw = os.getenv("ORDER_SIMULATOR_STEP_SEC", "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return STAGE_DELAYS_SECONDS.get(current_status, 180.0)


def simulate_order_lifecycle(order_id: str) -> None:
    """Progress a placed order through all remaining lifecycle states on schedule."""
    logger.info("Starting scheduled order simulator for %s", order_id)
    current_status = "PLACED"

    for _ in range(len(STATUS_SEQUENCE) - 1):
        delay_sec = get_step_interval_seconds(current_status)
        logger.info("Order %s waiting %.0fs before next transition from %s", order_id, delay_sec, current_status)
        time.sleep(delay_sec)
        try:
            with SessionLocal() as db:
                updated = advance_order_status(db, order_id=order_id)
                current_status = updated.status
                logger.info("Order %s -> %s", order_id, current_status)
                if current_status in ("DELIVERED", "CANCELLED"):
                    break
        except Exception as exc:
            logger.warning("Order simulator stopped for %s: %s", order_id, exc)
            break
