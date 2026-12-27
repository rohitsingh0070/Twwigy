"""Pydantic structured output schema for Twiggy Genie's multilingual intent layer."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CanonicalIntent = Literal[
    "search_food",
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

CanonicalAction = Literal[
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "ask_clarification",
]

CanonicalLanguage = Literal[
    "en",
    "hi",
    "hinglish",
    "kn",
    "ta",
    "te",
    "ml",
    "bn",
    "mr",
    "gu",
    "pa",
]

DietValue = Literal["veg", "jain", "eggetarian", "nonveg"]
SpiceBucket = Literal["low", "medium", "high"]


class ExtractedConstraints(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    diet: DietValue | None = None
    max_budget: float | None = Field(default=None, gt=0)
    spice_level: SpiceBucket | None = None
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    excluded_allergens: list[str] = Field(default_factory=list)
    max_delivery_time: int | None = Field(default=None, gt=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    quantity: int | None = Field(default=None, ge=1, le=50)
    restaurant_id: str | None = None
    dish_id: str | None = None
    dish_query: str | None = None
    order_id: str | None = None
    cheaper_than_previous: bool = False
    is_followup_reference: bool = False


class MultilingualIntent(BaseModel):
    """Structured output returned by the multilingual intent-understanding layer."""

    intent: CanonicalIntent
    language: CanonicalLanguage = "en"
    constraints: ExtractedConstraints = Field(default_factory=ExtractedConstraints)
    action: CanonicalAction = "search_restaurants"
    requires_clarification: bool = False
    clarification_question: str | None = None
