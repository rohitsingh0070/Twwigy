"""Deterministic distance-based ETA calculation service.

Model: ETA = prep_minutes + ceil((distance_km / avg_speed_kmh) * 60)
Note: This is a documented distance-based estimate, NOT a live map-routing ETA.
"""

from __future__ import annotations

import math
import os

EARTH_RADIUS_KM = 6371.0
DEFAULT_AVG_SPEED_KMH = 24.0

# Default city-center reference coordinates used when a user profile has not
# provided explicit lat/lng coordinates.
CITY_REFERENCE_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}


def get_avg_speed_kmh() -> float:
    raw = os.getenv("AVG_DELIVERY_SPEED_KMH", "").strip()
    if raw:
        try:
            speed = float(raw)
            if speed > 0:
                return speed
        except ValueError:
            pass
    return DEFAULT_AVG_SPEED_KMH


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def estimate_eta_minutes(
    *,
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
    city: str | None = None,
    avg_speed_kmh: float | None = None,
) -> tuple[int, float]:
    """Return (eta_minutes, distance_km) using the documented distance-based model."""
    if user_lat is None or user_lng is None:
        ref = CITY_REFERENCE_COORDS.get((city or "").strip().lower())
        if ref is None:
            # If no reference point is available, fall back to a flat 15 min travel estimate.
            return int(prep_minutes) + 15, 0.0
        user_lat, user_lng = ref

    distance_km = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    speed = avg_speed_kmh if (avg_speed_kmh and avg_speed_kmh > 0) else get_avg_speed_kmh()
    travel_minutes = math.ceil((distance_km / speed) * 60.0)
    return int(prep_minutes) + max(1, travel_minutes), round(distance_km, 2)
