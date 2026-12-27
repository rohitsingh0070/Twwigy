"""Centralized deterministic dietary, allergen, and safety guardrails.

Shared across restaurant search, menu filtering, cart add, preview, and checkout
so the same rules apply identically to REST endpoints and MCP tools.
"""

from __future__ import annotations

from collections.abc import Iterable

VALID_DIETS = ("veg", "jain", "eggetarian", "nonveg")


def is_dish_diet_compatible(
    *,
    diet: str | None,
    veg_type: str,
    jain_friendly: bool,
) -> bool:
    """Check whether a dish satisfies the user's dietary requirement.

    Critical rule: For `jain`, require explicit `jain_friendly=True`.
    Never infer Jain suitability from `veg_type == "veg"`.
    """
    if not diet:
        return True

    norm_diet = diet.strip().lower()
    norm_veg = veg_type.strip().lower()

    if norm_diet == "jain":
        return bool(jain_friendly)
    if norm_diet == "veg":
        return norm_veg == "veg"
    if norm_diet == "eggetarian":
        return norm_veg in ("veg", "egg")
    if norm_diet == "nonveg":
        return norm_veg in ("veg", "egg", "nonveg")

    # Unknown diet value fails closed.
    return False


def has_allergen_conflict(
    *,
    dish_allergens: Iterable[str] | None,
    excluded_allergens: Iterable[str] | None,
) -> tuple[bool, str | None]:
    """Check whether a dish conflicts with excluded allergens.

    Returns (is_conflict, reason). Fails closed if dish allergen metadata is
    missing (`None`) while the user has excluded allergens.
    """
    excluded = {a.strip().lower() for a in (excluded_allergens or []) if a and a.strip()}
    if not excluded:
        return False, None

    if dish_allergens is None:
        return True, "Allergen metadata is missing; cannot verify dish is allergen-safe."

    present = {a.strip().lower() for a in dish_allergens if a and a.strip()}
    overlap = sorted(present & excluded)
    if overlap:
        return True, f"Contains excluded allergen(s): {', '.join(overlap)}."

    return False, None


def is_dish_orderable(
    *,
    restaurant_is_open: bool,
    dish_is_available: bool,
    diet: str | None = None,
    veg_type: str = "veg",
    jain_friendly: bool = False,
    dish_allergens: Iterable[str] | None = None,
    excluded_allergens: Iterable[str] | None = None,
) -> tuple[bool, list[str]]:
    """Return (allowed, violation_reasons) for a dish given restaurant & user rules."""
    reasons: list[str] = []

    if not restaurant_is_open:
        reasons.append("Restaurant is currently closed and cannot accept orders.")

    if not dish_is_available:
        reasons.append("Dish is currently unavailable.")

    if not is_dish_diet_compatible(diet=diet, veg_type=veg_type, jain_friendly=jain_friendly):
        if diet and diet.strip().lower() == "jain":
            reasons.append("Dish is not explicitly marked Jain-friendly.")
        else:
            reasons.append(f"Dish ({veg_type}) violates '{diet}' dietary preference.")

    conflict, allergen_reason = has_allergen_conflict(
        dish_allergens=dish_allergens,
        excluded_allergens=excluded_allergens,
    )
    if conflict and allergen_reason:
        reasons.append(allergen_reason)

    return len(reasons) == 0, reasons
