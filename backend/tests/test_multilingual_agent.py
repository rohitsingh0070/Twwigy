"""Multilingual intent understanding, memory, MCP routing & safety test suite.

Covers all 10 required scenarios:
1. English: "I want spicy vegetarian food under ₹300."
2. Hindi/Roman: "Mujhe 300 rupaye ke andar vegetarian khana chahiye."
3. Hinglish + allergen negation: "Kuch spicy suggest karo but peanuts nahi hone chahiye."
4. Follow-up: "Make it two."
5. Modification/swap: "Paneer hata do aur kuch less spicy add karo."
6. Budget: "Mujhe ₹200 ke andar best food suggest karo."
7. Delivery ETA: "Koi restaurant batao jo 30 minutes ke andar deliver kare."
8. Jain: "Mujhe Jain food chahiye without onion and garlic."
9. Kannada: "Nanage spicy vegetarian food beku."
10. Ambiguous: "Mujhe kuch accha khana hai."
Plus: Unicode script detection (Devanagari, Kannada, Tamil, Telugu, etc.) & constraint memory.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent.nodes.workflow import (  # noqa: E402
    _detect_language,
    _extract_deterministic_multilingual,
    _merge_constraints,
)

BASE_PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": [], "default_budget": None}


def test_1_english_spicy_veg_under_300() -> None:
    p = _extract_deterministic_multilingual("I want spicy vegetarian food under ₹300.", BASE_PROFILE, {})
    assert p.language == "en"
    assert p.intent == "search_food"
    assert p.action == "search_restaurants"
    assert p.constraints.diet == "veg"
    assert p.constraints.max_budget == 300.0
    assert p.constraints.spice_level == "high"
    assert p.constraints.min_spice == 3
    assert p.constraints.dish_query is None


def test_2_hindi_roman_budget_veg() -> None:
    p = _extract_deterministic_multilingual("Mujhe 300 rupaye ke andar vegetarian khana chahiye.", BASE_PROFILE, {})
    assert p.language == "hinglish"
    assert p.intent == "search_food"
    assert p.action == "search_restaurants"
    assert p.constraints.diet == "veg"
    assert p.constraints.max_budget == 300.0


def test_3_hinglish_spicy_no_peanuts() -> None:
    p = _extract_deterministic_multilingual(
        "Kuch spicy suggest karo but peanuts nahi hone chahiye.", BASE_PROFILE, {}
    )
    assert p.language == "hinglish"
    assert p.intent == "search_food"
    assert p.constraints.spice_level == "high"
    assert "peanut" in p.constraints.excluded_allergens
    assert p.constraints.dish_query is None  # Must NOT pollute with "suggest" / "but"


def test_4_followup_make_it_two() -> None:
    p = _extract_deterministic_multilingual("Make it two.", BASE_PROFILE, {"last_dish_id": "D0001"})
    assert p.intent == "update_qty"
    assert p.action == "add_to_cart"
    assert p.constraints.quantity == 2


def test_4b_hinglish_followup_do_quantity() -> None:
    p = _extract_deterministic_multilingual("Do quantity kar do.", BASE_PROFILE, {"last_dish_id": "D0001"})
    assert p.intent == "update_qty"
    assert p.constraints.quantity == 2


def test_5_swap_paneer_for_less_spicy() -> None:
    p = _extract_deterministic_multilingual(
        "Paneer hata do aur kuch less spicy add karo.", BASE_PROFILE, {"last_dish_id": "D0010"}
    )
    assert p.intent == "swap_item"
    assert p.action == "search_restaurants"
    assert p.constraints.spice_level == "low"
    assert p.constraints.max_spice == 2
    assert p.constraints.dish_query is None

    # Verify constraint merge drops old dish_query="paneer" while keeping earlier safety rules
    prev = {"dish_query": "paneer", "diet": "veg", "max_budget": 300.0, "excluded_allergens": ["peanut"], "min_spice": 3}
    merged = _merge_constraints(prev, p.constraints.model_dump(exclude_none=True), p.intent)
    assert "dish_query" not in merged
    assert merged["diet"] == "veg"
    assert merged["max_budget"] == 300.0
    assert merged["excluded_allergens"] == ["peanut"]
    assert merged["max_spice"] == 2
    assert "min_spice" not in merged


def test_6_budget_under_200() -> None:
    p = _extract_deterministic_multilingual("Mujhe ₹200 ke andar best food suggest karo.", BASE_PROFILE, {})
    assert p.intent == "search_food"
    assert p.constraints.max_budget == 200.0


def test_7_delivery_within_30_minutes() -> None:
    p = _extract_deterministic_multilingual(
        "Koi restaurant batao jo 30 minutes ke andar deliver kare.", BASE_PROFILE, {}
    )
    assert p.intent == "search_food"
    assert p.action == "search_restaurants"
    assert p.constraints.max_delivery_time == 30


def test_8_jain_without_onion_garlic() -> None:
    p = _extract_deterministic_multilingual(
        "Mujhe Jain food chahiye without onion and garlic.", BASE_PROFILE, {}
    )
    assert p.intent == "search_food"
    assert p.constraints.diet == "jain"


def test_9_kannada_spicy_veg() -> None:
    p = _extract_deterministic_multilingual("Nanage spicy vegetarian food beku.", BASE_PROFILE, {})
    assert p.language == "kn"
    assert p.intent == "search_food"
    assert p.action == "search_restaurants"
    assert p.constraints.diet == "veg"
    assert p.constraints.spice_level == "high"
    assert p.constraints.dish_query is None  # Must NOT pollute with "nanage" / "beku"


def test_10_ambiguous_requests_clarification() -> None:
    p = _extract_deterministic_multilingual("Mujhe kuch accha khana hai.", BASE_PROFILE, {})
    assert p.intent == "clarify"
    assert p.action == "ask_clarification"
    assert p.requires_clarification is True


def test_unicode_script_detection() -> None:
    assert _detect_language("मुझे पनीर बिरयानी चाहिए") == "hi"
    assert _detect_language("ನನಗೆ ಮಸಾಲೆ ದೋಸೆ ಬೇಕು") == "kn"
    assert _detect_language("எனக்கு தோசை வேண்டும்") == "ta"
    assert _detect_language("నాకు బిర్యానీ కావాలి") == "te"
    assert _detect_language("എനിക്ക് ഭക്ഷണം വേണം") == "ml"
    assert _detect_language("আমি বিরিয়ানি খেতে চাই") == "bn"
    assert _detect_language("મને પનીર જોઈએ છે") == "gu"
    assert _detect_language("ਮੈਨੂੰ ਪਨੀਰ ਚਾਹੀਦਾ ਹੈ") == "pa"


def test_constraint_memory_preserves_allergens_and_budget() -> None:
    prev = {"diet": "veg", "max_budget": 300.0, "excluded_allergens": ["peanut"], "max_delivery_time": 30}
    curr = {"dish_query": "paneer", "is_followup_reference": True}
    merged = _merge_constraints(prev, curr, "search_food")
    assert merged["dish_query"] == "paneer"
    assert merged["diet"] == "veg"
    assert merged["max_budget"] == 300.0
    assert merged["max_delivery_time"] == 30
    assert merged["excluded_allergens"] == ["peanut"]
