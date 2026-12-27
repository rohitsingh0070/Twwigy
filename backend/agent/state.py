"""Typed state schema for the Genie LangGraph workflow."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

IntentType = Literal[
    "search_food",
    "discover",
    "select_menu",
    "add_to_cart",
    "update_qty",
    "remove_item",
    "swap_item",
    "view_cart",
    "preview_order",
    "confirm_order",
    "confirm_high_value",
    "track_order",
    "cancel_order",
    "clarify",
]


class ToolTraceEntry(TypedDict):
    tool: str
    status: Literal["running", "completed", "failed"]
    duration_ms: int
    summary: str


class AgentState(TypedDict, total=False):
    conversation_id: str
    user_id: str
    bearer_token: str
    user_request: str
    history: list[dict[str, str]]
    profile: dict[str, Any]
    language: str
    intent: IntentType
    action: str
    constraints: dict[str, Any]
    # Persisted across follow-up turns unless explicitly overridden by the user
    active_constraints: dict[str, Any]
    candidate_restaurants: list[dict[str, Any]]
    candidate_dishes: list[dict[str, Any]]
    last_dish_id: str | None
    last_restaurant_id: str | None
    last_order_id: str | None
    cart_summary: dict[str, Any] | None
    confirmation_id: str | None
    requires_high_value_approval: bool
    approval_state: Literal["none", "awaiting_approval", "awaiting_high_value", "approved", "placed"]
    needs_clarification: bool
    assistant_reply: str
    tool_trace: list[ToolTraceEntry]
    used_llm: bool
