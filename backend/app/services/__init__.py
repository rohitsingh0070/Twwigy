"""Shared commerce service layer (used by REST routers and MCP tools)."""

from .cart_service import add_to_cart, remove_cart_item, update_cart_item, view_cart
from .errors import CommerceError
from .eta_service import estimate_eta_minutes, haversine_km
from .order_service import (
    advance_order_status,
    cancel_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)
from .restaurant_service import (
    get_restaurant_by_id,
    get_restaurant_menu,
    search_restaurants,
)

__all__ = [
    "CommerceError",
    "add_to_cart",
    "advance_order_status",
    "cancel_order",
    "estimate_eta_minutes",
    "get_restaurant_by_id",
    "get_restaurant_menu",
    "haversine_km",
    "list_orders",
    "place_order",
    "preview_order",
    "remove_cart_item",
    "search_restaurants",
    "track_order",
    "update_cart_item",
    "view_cart",
]
