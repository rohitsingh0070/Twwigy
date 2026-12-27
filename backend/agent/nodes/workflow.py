"""Multilingual LangGraph workflow nodes for Twiggy Genie.

Key properties:
- Pydantic-validated multilingual intent layer (English, Hindi, Hinglish, Kannada,
  Tamil, Telugu, Malayalam, Bengali, Marathi, Gujarati, Punjabi & mixed).
- Preserves and merges `active_constraints` across follow-up turns in LangGraph state.
- Distinguishes dietary preferences from per-message allergen exclusions.
- Routes ALL commerce operations strictly through the 8 MCP tools.
- Never fabricates data and never bypasses backend guardrails or confirmation gates.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from agent.mcp_client import call_mcp_tool_inprocess
from agent.prompts import MULTILINGUAL_INTENT_PROMPT, SYSTEM_PROMPT
from agent.schemas import MultilingualIntent
from agent.state import AgentState, ToolTraceEntry
from app.database.session import SessionLocal
from app.models import UserProfile

KNOWN_CITIES = ("bengaluru", "mumbai", "delhi", "hyderabad", "chennai", "pune")
KNOWN_CUISINES = (
    "south indian",
    "north indian",
    "chinese",
    "biryani",
    "desserts",
    "seafood",
    "street food",
    "healthy",
)

# Canonical dish keywords mapped to clean English DB search tokens
KNOWN_DISH_MAP: dict[str, str] = {
    "biryani": "biryani",
    "biriyani": "biryani",
    "बिरयानी": "biryani",
    "paneer": "paneer",
    "पनीर": "paneer",
    "dosa": "dosa",
    "दोसा": "dosa",
    "डोसा": "dosa",
    "masala dosa": "masala dosa",
    "mysore dosa": "mysore masala dosa",
    "idli": "idli",
    "इडली": "idli",
    "vada": "vada",
    "medu vada": "medu vada",
    "upma": "upma",
    "noodles": "noodles",
    "noodle": "noodles",
    "hakka": "hakka",
    "manchurian": "manchurian",
    "fried rice": "fried rice",
    "schezwan": "schezwan",
    "lemon rice": "lemon rice",
    "jeera rice": "jeera rice",
    "prawn": "prawn",
    "prawns": "prawn",
    "fish": "fish",
    "crab": "crab",
    "chicken": "chicken",
    "चिकन": "chicken",
    "mutton": "mutton",
    "egg": "egg",
    "anda": "egg",
    "dal": "dal",
    "dal makhani": "dal makhani",
    "chole": "chole",
    "bhature": "bhature",
    "paratha": "paratha",
    "aloo paratha": "aloo paratha",
    "pav bhaji": "pav bhaji",
    "vada pav": "vada pav",
    "dabeli": "dabeli",
    "pani puri": "pani puri",
    "bhel": "bhel",
    "chaat": "chaat",
    "thali": "thali",
    "khichdi": "khichdi",
    "salad": "salad",
    "sprouts": "sprouts",
    "quinoa": "quinoa",
    "brownie": "brownie",
    "gulab jamun": "gulab jamun",
    "rasmalai": "rasmalai",
    "custard": "custard",
    "chikki": "chikki",
    "rogan josh": "rogan josh",
    "kathi roll": "kathi roll",
    "kung pao": "kung pao",
    "chilli paneer": "chilli paneer",
    "kadai paneer": "kadai paneer",
    "butter chicken": "butter chicken",
    "chettinad": "chettinad",
}

ALLERGEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut", "peanuts", "moongfali", "mungfali", "groundnut", "groundnuts", "shenga"),
    "dairy": ("dairy", "milk", "doodh", "lactose", "butter", "cheese", "cream"),
    "gluten": ("gluten", "wheat", "maida", "gehu"),
    "soy": ("soy", "soya", "soybean"),
    "egg": ("egg", "eggs", "anda", "ande", "mutte"),
    "shellfish": ("shellfish", "prawn", "prawns", "shrimp", "crab", "jhinga"),
    "tree_nut": ("tree_nut", "tree nut", "nuts", "almond", "badam", "cashew", "kaju", "walnut"),
}

HINGLISH_MARKERS = {
    "mujhe", "muje", "mera", "meri", "mere", "chahiye", "chahie", "kar", "karo", "kardo",
    "doo", "dedo", "batao", "dikhao", "hai", "hain", "nahi", "nahin", "hone", "honi",
    "rupaye", "rupay", "accha", "acha", "khana", "khaana", "kuch", "aur", "bhi", "kam",
    "sasta", "teekha", "isme", "isko", "usko", "wala", "wali", "hata", "mangwa", "mangwao",
    "ek", "do", "teen", "char", "paanch", "andar", "mein", "bina", "bilkul", "sakte",
}

KANNADA_MARKERS = {"nanage", "beku", "khara", "bega", "bada", "oota", "tindi", "illade", "kodi", "alli", "ondu", "eradu"}

NUMBER_WORDS: dict[str, int] = {
    "one": 1, "ek": 1, "ondu": 1,
    "two": 2, "do": 2, "eradu": 2,
    "three": 3, "teen": 3, "mooru": 3,
    "four": 4, "char": 4, "naalku": 4,
    "five": 5, "paanch": 5, "panch": 5,
    "ten": 10, "das": 10,
}


def _call_tool(state: AgentState, name: str, args: dict[str, Any] | None = None) -> tuple[dict[str, Any], ToolTraceEntry]:
    return call_mcp_tool_inprocess(
        bearer_token=state["bearer_token"],
        user_id=state["user_id"],
        name=name,
        arguments=args,
    )


def load_profile(state: AgentState) -> dict[str, Any]:
    """Read-only load of the authenticated user's saved profile."""
    with SessionLocal() as db:
        prof = db.get(UserProfile, state["user_id"])
        if prof is None:
            return {"profile": {"city": "Bengaluru", "diet": "veg", "allergens": [], "default_budget": None}}
        return {
            "profile": {
                "city": prof.city,
                "diet": prof.diet,
                "allergens": list(prof.allergens or []),
                "default_budget": float(prof.default_budget) if prof.default_budget is not None else None,
                "address": prof.address,
            }
        }


def _detect_language(text: str) -> str:
    """Detect user language from Unicode script or Roman-script markers."""
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    if re.search(r"[\u0C80-\u0CFF]", text):
        return "kn"
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    if re.search(r"[\u0D00-\u0D7F]", text):
        return "ml"
    if re.search(r"[\u0980-\u09FF]", text):
        return "bn"
    if re.search(r"[\u0A80-\u0AFF]", text):
        return "gu"
    if re.search(r"[\u0A00-\u0A7F]", text):
        return "pa"

    words = set(re.findall(r"[a-z]+", text.lower()))
    if words & KANNADA_MARKERS:
        return "kn"
    if words & HINGLISH_MARKERS:
        return "hinglish"
    return "en"


def _extract_excluded_allergens(low: str) -> list[str]:
    """Detect negated allergens such as 'peanuts nahi', 'no peanuts', 'without nuts'."""
    neg_triggers = (
        "no ", "without ", "nahi", "nahin", "mat", "bina", "bilkul nahi",
        "exclude", "avoid", "allergic", "allergy", "free", "illade", "illai", "vaddhu",
    )
    has_negation = any(t in low for t in neg_triggers)
    if not has_negation:
        return []

    found: list[str] = []
    for canonical, synonyms in ALLERGEN_SYNONYMS.items():
        if any(re.search(rf"\b{re.escape(sym)}\b", low) for sym in synonyms):
            found.append(canonical)
    return sorted(set(found))


def _extract_dish_query(low: str) -> str | None:
    """Extract canonical English dish keyword(s) without letting filler words pollute search."""
    # Prefer longest known dish phrases first ("mysore dosa", "dal makhani", "paneer", etc.)
    for phrase in sorted(KNOWN_DISH_MAP.keys(), key=len, reverse=True):
        if phrase in low:
            # Skip allergen negation mentions like "peanuts nahi" or "egg allergy"
            if phrase in ("egg", "anda") and any(t in low for t in ("allergic", "allergy", "without egg", "no egg", "egg nahi")):
                continue
            return KNOWN_DISH_MAP[phrase]
    return None


def _extract_with_gemini(user_text: str, profile: dict[str, Any], state: AgentState) -> MultilingualIntent | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    if os.getenv("GEMINI_ENABLED", "true").strip().lower() in ("0", "false", "no"):
        return None
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_google_genai import ChatGoogleGenerativeAI

        model_name = os.getenv("GEMINI_MODEL", "gemini-flash-latest").strip()
        timeout_sec = float(os.getenv("GEMINI_TIMEOUT_SEC", "4.5"))
        llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=0,
            timeout=timeout_sec,
            max_retries=0,
        )
        context = {
            "profile": profile,
            "active_constraints": state.get("active_constraints") or {},
            "last_dish_id": state.get("last_dish_id"),
            "last_restaurant_id": state.get("last_restaurant_id"),
            "last_order_id": state.get("last_order_id"),
            "approval_state": state.get("approval_state"),
        }
        msg = llm.invoke(
            [
                SystemMessage(content=SYSTEM_PROMPT + "\n" + MULTILINGUAL_INTENT_PROMPT),
                HumanMessage(content=f"Context: {json.dumps(context)}\nUser message: {user_text}"),
            ]
        )
        if isinstance(msg.content, list):
            raw = "".join(
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in msg.content
            ).strip()
        else:
            raw = str(msg.content).strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE | re.DOTALL)
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not match:
            return None
        parsed = json.loads(match.group(0))
        return MultilingualIntent.model_validate(parsed)
    except Exception:
        return None


def _extract_deterministic_multilingual(
    text: str,
    profile: dict[str, Any],
    state: AgentState,
) -> MultilingualIntent:
    """Fast, reliable multilingual intent & constraint extractor."""
    low = text.strip().lower()
    lang = _detect_language(text)
    constraints: dict[str, Any] = {}

    # Explicit IDs
    rest_match = re.search(r"\b(r\d{3})\b", low, re.IGNORECASE)
    if rest_match:
        constraints["restaurant_id"] = rest_match.group(1).upper()
    dish_match = re.search(r"\b(d\d{4})\b", low, re.IGNORECASE)
    if dish_match:
        constraints["dish_id"] = dish_match.group(1).upper()
    order_match = re.search(
        r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
        low,
    )
    if order_match:
        constraints["order_id"] = order_match.group(1)

    # City
    for c in KNOWN_CITIES:
        if c in low:
            constraints["city"] = c.title()
            break

    # Cuisine
    for cui in KNOWN_CUISINES:
        if cui in low:
            constraints["cuisine"] = cui.title()
            break

    # Diet (strictly distinct from allergens)
    if any(p in low for p in ("jain", "without onion and garlic", "no onion", "bina pyaz", "pyaz lehsun bina")):
        constraints["diet"] = "jain"
    elif any(p in low for p in ("eggetarian", "egg only")):
        constraints["diet"] = "eggetarian"
    elif any(p in low for p in ("nonveg", "non-veg", "non veg", "chicken", "prawn", "fish", "mutton", "crab")):
        constraints["diet"] = "nonveg"
    elif any(p in low for p in ("vegetarian", "pure veg", "shakahari")) or re.search(r"\bveg\b", low):
        constraints["diet"] = "veg"

    # Allergen exclusions ("peanuts nahi", "no peanuts", "without nuts", etc.)
    excluded = _extract_excluded_allergens(low)
    if excluded:
        constraints["excluded_allergens"] = excluded

    # Budget / price limit ("under 300", "300 rupaye ke andar", "₹200 ke andar")
    price_m = re.search(
        r"(?:under|below|max|<=|within)\s*₹?\s*(\d{2,5})"
        r"|₹?\s*(\d{2,5})\s*(?:rupaye|rupees|rs|inr|₹)?\s*(?:ke\s*andar|se\s*kam|ke\s*neeche|andar|budget)",
        low,
    )
    if price_m:
        val = price_m.group(1) or price_m.group(2)
        if val:
            constraints["max_budget"] = float(val)
    elif "sasta" in low or "cheaper" in low:
        constraints["cheaper_than_previous"] = True

    # Delivery ETA ("in 30 minutes", "30 minutes ke andar", "within 25 mins")
    eta_m = re.search(
        r"(?:in|within|under)\s*(\d{1,3})\s*(?:min|mins|minute|minutes)"
        r"|(\d{1,3})\s*(?:min|mins|minute|minutes)\s*(?:ke\s*andar|mein|me|andar)",
        low,
    )
    if eta_m:
        val = eta_m.group(1) or eta_m.group(2)
        if val:
            constraints["max_delivery_time"] = int(val)

    # Spice level (multilingual: English, Hindi, Hinglish, Kannada)
    if any(p in low for p in ("less spicy", "kam spicy", "not spicy", "mild", "kam mirch", "thoda kam spicy", "kadime khara")):
        constraints["spice_level"] = "low"
        constraints["max_spice"] = 2
    elif any(p in low for p in ("spicy", "teekha", "tikha", "khara", "hot", "mirch", "jhaal")):
        constraints["spice_level"] = "high"
        constraints["min_spice"] = 3

    # Quantity (English + Hindi + Kannada words)
    if any(p in low for p in ("make it two", "do quantity", "double it", "two quantity", "2 quantity")):
        constraints["quantity"] = 2
    elif any(p in low for p in ("ek aur", "one more", "add one more")):
        constraints["quantity"] = 1
        constraints["is_followup_reference"] = True
    else:
        for word, num in NUMBER_WORDS.items():
            if re.search(rf"\b{word}\b", low) and any(
                k in low for k in ("order", "add", "qty", "quantity", "dishes", "dish", "kar do", "bhej", "mere liye", "make it", "for")
            ):
                constraints["quantity"] = num
                break
        if "quantity" not in constraints and any(k in low for k in ("order", "add", "qty", "quantity", "make it")):
            num_m = re.search(r"\b([1-9]|[1-4]\d)\b", low)
            if num_m:
                val = int(num_m.group(1))
                if val != int(constraints.get("max_budget", -1)) and val != int(constraints.get("max_delivery_time", -1)):
                    constraints["quantity"] = val

    # Follow-up reference detection
    if any(p in low for p in ("isko", "usko", "ye wala", "yeh wala", "isme se", "same item", "this one", "that one")):
        constraints["is_followup_reference"] = True

    # Dish keyword extraction
    dish_q = _extract_dish_query(low)
    if dish_q and not any(p in low for p in ("hata do", "remove paneer", "replace this paneer")):
        constraints["dish_query"] = dish_q

    approval_state = state.get("approval_state", "none")

    # 1. Explicit checkout confirmation (handles English, Hinglish, and common spelling)
    has_neg = any(p in low for p in ("nahi", "mat ", "not ", "don't", "dont", "cancel", "no "))
    if any(p in low for p in ("confirm high value", "approve high value", "yes confirm high")):
        return MultilingualIntent.model_validate(
            {"intent": "confirm_high_value", "language": lang, "constraints": constraints, "action": "place_order"}
        )
    if (
        approval_state in ("awaiting_approval", "awaiting_high_value")
        and not has_neg
        and any(
            p in low
            for p in (
                "yes", "yep", "confirm", "conform", "conferm", "place order",
                "order place", "approve", "proceed", "go ahead", "haan", "ha kar do", "kar do", "ok",
            )
        )
    ):
        intent = "confirm_high_value" if approval_state == "awaiting_high_value" else "confirm_order"
        return MultilingualIntent.model_validate(
            {"intent": intent, "language": lang, "constraints": constraints, "action": "place_order"}
        )

    # 2. Swap / remove + add alternative ("paneer hata do aur kuch less spicy add karo")
    if (
        any(p in low for p in ("hata", "remove", "replace", "swap", "change"))
        and any(p in low for p in ("add", "kuch", "less spicy", "kam spicy", "dusra", "alternative", "instead"))
    ):
        return MultilingualIntent.model_validate(
            {"intent": "swap_item", "language": lang, "constraints": constraints, "action": "search_restaurants"}
        )

    # 3. Cancel order
    if "cancel" in low and ("order" in low or state.get("last_order_id") or "order_id" in constraints):
        return MultilingualIntent.model_validate(
            {"intent": "cancel_order", "language": lang, "constraints": constraints, "action": "cancel_order"}
        )

    # 4. Track order
    if any(p in low for p in ("track", "order status", "where is my order", "mera order kaha")):
        return MultilingualIntent.model_validate(
            {"intent": "track_order", "language": lang, "constraints": constraints, "action": "track_order"}
        )

    # 5. Preview checkout ("Order Place", "preview checkout")
    if any(p in low for p in ("preview", "checkout", "place order", "order place", "ready to order")):
        return MultilingualIntent.model_validate(
            {"intent": "preview_order", "language": lang, "constraints": constraints, "action": "preview_order"}
        )

    # 6. View cart (never hijack "add ... to my cart"!)
    if (
        any(p in low for p in ("view cart", "show cart", "my cart", "cart dikhao", "what's in my cart"))
        and not any(p in low for p in ("add", "daal", "dal", "rakh", "remove", "hata", "delete"))
    ):
        return MultilingualIntent.model_validate(
            {"intent": "view_cart", "language": lang, "constraints": constraints, "action": "view_cart"}
        )

    # 7. Remove item
    if any(p in low for p in ("remove", "delete", "clear cart", "hata do", "nikal do")):
        return MultilingualIntent.model_validate(
            {"intent": "remove_item", "language": lang, "constraints": constraints, "action": "view_cart"}
        )

    # 8. Update quantity ("make it two", "do quantity kar do", "ek aur add kar do")
    if any(p in low for p in ("make it ", "do quantity", "update quantity", "change quantity", "ek aur")):
        return MultilingualIntent.model_validate(
            {"intent": "update_qty", "language": lang, "constraints": constraints, "action": "add_to_cart"}
        )

    # 9. Explicit or natural add to cart (English + Hinglish + follow-up references)
    has_add_intent = any(
        p in low
        for p in (
            "add to cart", "add to my cart", "to my cart", "in my cart", "into my cart",
            "add in cart", "in cart", "to cart", "cart mein", "cart me",
            "daal do", "dal do", "rakh do", "add kar", "add this", "add that", "add it",
            "add thid", "add dish", "add deas", "this dish", "this one",
        )
    ) or (
        ("add" in low or "ye wala" in low or "yeh wala" in low or "isko" in low or "first" in low or "second" in low or "third" in low or "1st" in low or "2nd" in low or "3rd" in low)
        and bool(state.get("last_dish_id") or state.get("candidate_dishes"))
    )
    if "dish_id" in constraints or (has_add_intent and not any(p in low for p in ("remove", "hata", "delete", "preview", "view cart", "show cart"))):
        return MultilingualIntent.model_validate(
            {"intent": "add_to_cart", "language": lang, "constraints": constraints, "action": "add_to_cart"}
        )

    # 10. Menu request
    if "menu" in low and ("restaurant_id" in constraints or state.get("last_restaurant_id")):
        return MultilingualIntent.model_validate(
            {"intent": "select_menu", "language": lang, "constraints": constraints, "action": "get_menu"}
        )

    # 11. Ambiguous request -> ask ONE short, focused clarifying question
    has_signal = any(
        k in constraints
        for k in ("cuisine", "diet", "max_budget", "max_delivery_time", "spice_level", "excluded_allergens", "dish_query", "restaurant_id", "dish_id")
    )
    if not has_signal and not constraints.get("cheaper_than_previous"):
        return MultilingualIntent.model_validate(
            {
                "intent": "clarify",
                "language": lang,
                "constraints": constraints,
                "action": "ask_clarification",
                "requires_clarification": True,
            }
        )

    return MultilingualIntent.model_validate(
        {"intent": "search_food", "language": lang, "constraints": constraints, "action": "search_restaurants"}
    )


def _merge_constraints(prev: dict[str, Any], current: dict[str, Any], intent: str) -> dict[str, Any]:
    """Merge follow-up constraints into active_constraints without dropping earlier safety rules."""
    merged = dict(prev or {}) if current.get("is_followup_reference") or current.get("cheaper_than_previous") or intent == "swap_item" or (
        intent == "search_food" and not current.get("dish_query") and bool(current.get("spice_level"))
    ) else {}

    # Always preserve previously stated allergen exclusions within the conversation
    prev_allergens = set(prev.get("excluded_allergens") or []) if prev else set()
    curr_allergens = set(current.get("excluded_allergens") or [])
    if prev_allergens or curr_allergens:
        merged["excluded_allergens"] = sorted(prev_allergens | curr_allergens)

    if intent == "swap_item":
        merged.pop("dish_query", None)

    for k, v in current.items():
        if v is None or k in ("excluded_allergens", "is_followup_reference", "cheaper_than_previous"):
            continue
        merged[k] = v

    if current.get("cheaper_than_previous") and merged.get("max_budget"):
        merged["max_budget"] = max(100.0, float(merged["max_budget"]) - 50.0)

    # Keep spice min/max consistent when switching from high -> low or low -> high
    if current.get("spice_level") == "low":
        merged.pop("min_spice", None)
        merged["max_spice"] = 2
    elif current.get("spice_level") == "high":
        merged.pop("max_spice", None)
        merged["min_spice"] = 3

    return merged


def parse_intent(state: AgentState) -> dict[str, Any]:
    """Multilingual intent-understanding node (Pydantic-validated)."""
    profile = state.get("profile") or {}
    text = state.get("user_request", "")
    det = _extract_deterministic_multilingual(text, profile, state)

    # Try Gemini only when message is ambiguous/regional-script and LLM is enabled
    should_try_llm = det.intent == "clarify" or det.language in ("hi", "ta", "te", "ml", "bn", "mr", "gu", "pa")
    used_llm = False
    parsed = det

    if should_try_llm:
        gem = _extract_with_gemini(text, profile, state)
        if gem is not None:
            used_llm = True
            # Merge deterministic allergen exclusions so LLM never drops a negation
            merged_al = sorted(set(gem.constraints.excluded_allergens) | set(det.constraints.excluded_allergens))
            gem.constraints.excluded_allergens = merged_al
            if not gem.constraints.diet and det.constraints.diet:
                gem.constraints.diet = det.constraints.diet
            parsed = gem

    prev_active = state.get("active_constraints") or {}
    curr_dict = parsed.constraints.model_dump(exclude_none=True)
    merged = _merge_constraints(prev_active, curr_dict, parsed.intent)

    return {
        "language": parsed.language,
        "intent": parsed.intent,
        "action": parsed.action,
        "constraints": merged,
        "active_constraints": merged,
        "needs_clarification": bool(parsed.requires_clarification),
        "used_llm": used_llm,
    }


def _spice_label(level: int | None) -> str:
    if level is None:
        return "Medium"
    if level <= 1:
        return "Mild"
    if level <= 3:
        return "Medium"
    return "Spicy"


def _format_dish_block(d: dict[str, Any], reasons: list[str]) -> str:
    why = "\n".join(f"  - {r}" for r in reasons)
    return (
        f"• Dish: {d['name']} [{d['id']}]\n"
        f"  Price: ₹{d['price']:.0f} · Spice Level: {_spice_label(d.get('spice_level'))} · "
        f"Delivery Estimate: {d.get('eta_minutes', '—')} min · Rating: ★ {d['rating']}\n"
        f"  Why this matches:\n{why}"
    )


def _localized_clarify(lang: str) -> str:
    if lang == "hi":
        return "आप नॉर्थ इंडियन, साउथ इंडियन, या कोई खास डिश (जैसे पनीर या बिरयानी) पसंद करेंगे?"
    if lang == "hinglish":
        return "Aap North Indian pasand karenge ya South Indian? Koi budget ya spice preference bhi bata sakte ho."
    if lang == "kn":
        return "Nimge North Indian ishta na athava South Indian food beka?"
    return "Would you prefer North Indian or South Indian food?"


def _localized_empty(lang: str, query: str | None, city: str | None) -> str:
    target = f" '{query}'" if query else ""
    if lang == "hi":
        return f"{city or 'आपके शहर'} में सभी शर्तों के साथ{target} कोई डिश नहीं मिली। क्या आप बजट या डिलीवरी टाइम बढ़ाना चाहेंगे?"
    if lang == "hinglish":
        return f"Mujhe {city or 'aapke city'} mein aapki saari requirements ke saath{target} koi option nahi mila. Kya budget ya delivery time thoda badha dein?"
    if lang == "kn":
        return f"{city or 'nimma ooralli'} ella conditions ge sariyaguva{target} option sigalilla. Budget athava delivery time hecchisbeka?"
    return "I couldn't find an option matching all your requirements. Would you like to increase your budget or delivery time?"


def _localized_intro(lang: str, count: int, query: str | None, diet: str | None) -> str:
    q_txt = f" '{query}'" if query else ""
    d_txt = f" {diet}" if diet else ""
    if lang == "hi":
        return f"मुझे आपके लिए {count} बेहतरीन{d_txt}{q_txt} विकल्प मिले!"
    if lang == "hinglish":
        return f"Mujhe aapke liye {count} badhiya{d_txt}{q_txt} options mile!"
    if lang == "kn":
        return f"Nimage {count} uttama{d_txt}{q_txt} options sigive!"
    return f"I found {count} great{d_txt}{q_txt} option(s) for you!"


def _localized_add_followup(lang: str) -> str:
    if lang == "hi":
        return "क्या आप और आइटम जोड़ना चाहेंगे या चेकआउट के लिए आगे बढ़ना चाहेंगे?"
    if lang == "hinglish":
        return "Kya aap aur items add karna chahenge ya checkout ke liye proceed karein?"
    return "Would you like to add more items or proceed to checkout?"


def generate_response(state: AgentState) -> dict[str, Any]:
    """Guaranteed final conversational response node after every MCP tool execution."""
    existing = (state.get("assistant_reply") or "").strip()
    trace = state.get("tool_trace") or []
    lang = state.get("language", "en")
    intent = state.get("intent", "")

    failed = [t for t in trace if t.get("status") == "failed"]
    if failed and (not existing or "successfully" in existing.lower()):
        last_fail = failed[-1]
        tool_name = last_fail.get("tool", "tool")
        err_msg = last_fail.get("summary") or "The requested operation could not be completed."
        if lang == "hi":
            return {"assistant_reply": f"क्षमा करें, {tool_name} पूरा नहीं हो सका: {err_msg}"}
        if lang == "hinglish":
            return {"assistant_reply": f"Sorry, {tool_name} fail ho gaya: {err_msg}. Kripya dobara koshish karein."}
        return {"assistant_reply": f"Sorry, I couldn't complete {tool_name}: {err_msg}"}

    if existing:
        return {"assistant_reply": existing}

    last_tool = trace[-1]["tool"] if trace else None
    if last_tool:
        return {
            "assistant_reply": (
                f"I completed {last_tool} for your request. "
                + (
                    _localized_add_followup(lang)
                    if intent in ("add_to_cart", "update_qty")
                    else "What would you like to do next?"
                )
            )
        }
    return {"assistant_reply": _localized_clarify(lang)}


def execute_workflow(state: AgentState) -> dict[str, Any]:
    """Execute the resolved multilingual intent strictly through MCP tools."""
    intent = state.get("intent", "search_food")
    lang = state.get("language", "en")
    constraints = state.get("constraints") or {}
    profile = state.get("profile") or {}
    trace: list[ToolTraceEntry] = []
    updates: dict[str, Any] = {"needs_clarification": False}

    # --- 1. Clarification ---
    if intent == "clarify":
        updates["needs_clarification"] = True
        updates["assistant_reply"] = _localized_clarify(lang)
        updates["tool_trace"] = trace
        return updates

    # --- 2. View cart ---
    if intent == "view_cart":
        cart, entry = _call_tool(state, "view_cart")
        trace.append(entry)
        updates["cart_summary"] = cart
        if not cart.get("items"):
            updates["assistant_reply"] = (
                "Aapka cart abhi empty hai. Batayein kya order karna hai!"
                if lang == "hinglish"
                else "Your cart is currently empty. Tell me what you'd like to eat!"
            )
        else:
            lines = [f"• {i['quantity']}× {i['dish_name']} — ₹{i['line_total']:.0f}" for i in cart["items"]]
            updates["assistant_reply"] = (
                f"Your cart from {cart.get('restaurant_name')}:\n"
                + "\n".join(lines)
                + f"\nSubtotal: ₹{cart['subtotal']:.2f} · Delivery: ₹{cart['delivery_fee']:.2f} "
                + f"· Taxes: ₹{cart['taxes']:.2f}\nTotal: ₹{cart['total']:.2f}"
            )
        updates["tool_trace"] = trace
        return updates

    # --- 3. Food search / discovery / swap alternative ---
    if intent in ("search_food", "discover", "swap_item"):
        search_args: dict[str, Any] = {
            "city": constraints.get("city") or profile.get("city"),
        }
        if constraints.get("cuisine"):
            search_args["cuisine"] = constraints["cuisine"]
        if constraints.get("diet"):
            search_args["diet"] = constraints["diet"]
        if constraints.get("excluded_allergens"):
            search_args["exclude_allergens"] = constraints["excluded_allergens"]
        if constraints.get("max_budget") is not None:
            search_args["max_price"] = constraints["max_budget"]
        if constraints.get("max_delivery_time") is not None:
            search_args["max_eta"] = constraints["max_delivery_time"]
        if constraints.get("min_spice") is not None:
            search_args["min_spice"] = constraints["min_spice"]
        if constraints.get("max_spice") is not None:
            search_args["max_spice"] = constraints["max_spice"]
        if constraints.get("dish_query"):
            search_args["query"] = constraints["dish_query"]

        res, entry = _call_tool(state, "search_restaurants", search_args)
        trace.append(entry)
        if "error" in res:
            updates["assistant_reply"] = f"Couldn't search restaurants right now: {res.get('message')}"
            updates["tool_trace"] = trace
            return updates

        restaurants = res.get("restaurants", [])
        if not restaurants:
            updates["candidate_restaurants"] = []
            updates["candidate_dishes"] = []
            updates["needs_clarification"] = True
            updates["assistant_reply"] = _localized_empty(
                lang, search_args.get("query"), search_args.get("city")
            )
            updates["tool_trace"] = trace
            return updates

        effective_diet = constraints.get("diet") or profile.get("diet")
        effective_allergens = sorted(
            set(profile.get("allergens") or []) | set(constraints.get("excluded_allergens") or [])
        )
        top_dishes = []
        sections = []

        for r in restaurants[:3]:
            block_lines = [f"Restaurant: {r['name']} ({r['id']}) — ★ {r['rating']} · {r['cuisine']}"]
            for d in r.get("matching_dishes", [])[:2]:
                reasons: list[str] = []
                if effective_diet:
                    reasons.append(f"{effective_diet.capitalize()} compatible")
                if search_args.get("max_price") is not None:
                    reasons.append(f"Within your ₹{int(search_args['max_price'])} budget")
                if search_args.get("max_eta") is not None:
                    reasons.append(f"Arrives within {search_args['max_eta']} minutes")
                if search_args.get("min_spice") is not None:
                    reasons.append("Matches your spicy preference")
                elif search_args.get("max_spice") is not None:
                    reasons.append("Less spicy / mild option")
                if effective_allergens:
                    reasons.append(f"Free from {', '.join(effective_allergens)}")
                if not reasons:
                    reasons.append("Top rated open restaurant match")

                block_lines.append(_format_dish_block(d, reasons))
                top_dishes.append(d)
            sections.append("\n".join(block_lines))

        updates["candidate_restaurants"] = restaurants
        updates["candidate_dishes"] = top_dishes
        updates["last_restaurant_id"] = restaurants[0]["id"]
        if top_dishes:
            updates["last_dish_id"] = top_dishes[0]["id"]

        intro = _localized_intro(lang, res["count"], search_args.get("query"), effective_diet)
        swap_prefix = (
            "Maine less spicy alternatives dhoond liye hain:\n\n"
            if intent == "swap_item" and lang == "hinglish"
            else "I've found alternative options for you:\n\n"
            if intent == "swap_item"
            else ""
        )
        updates["assistant_reply"] = f"{swap_prefix}{intro}\n\n" + "\n\n".join(sections)
        updates["tool_trace"] = trace
        return updates

    # --- 4. Get restaurant menu ---
    if intent == "select_menu":
        rid = constraints.get("restaurant_id") or state.get("last_restaurant_id")
        if not rid:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = "Which restaurant's menu would you like to view (for example, R001)?"
            updates["tool_trace"] = trace
            return updates

        menu_args: dict[str, Any] = {"restaurant_id": rid}
        if constraints.get("diet"):
            menu_args["diet"] = constraints["diet"]
        if constraints.get("excluded_allergens"):
            menu_args["exclude_allergens"] = constraints["excluded_allergens"]
        if constraints.get("max_budget") is not None:
            menu_args["max_price"] = constraints["max_budget"]
        if constraints.get("min_spice") is not None:
            menu_args["min_spice"] = constraints["min_spice"]
        if constraints.get("max_spice") is not None:
            menu_args["max_spice"] = constraints["max_spice"]
        if constraints.get("max_delivery_time") is not None:
            menu_args["max_eta"] = constraints["max_delivery_time"]

        menu, entry = _call_tool(state, "get_menu", menu_args)
        trace.append(entry)
        if "error" in menu:
            updates["assistant_reply"] = f"Couldn't load menu: {menu.get('message')}"
            updates["tool_trace"] = trace
            return updates

        rest = menu["restaurant"]
        updates["last_restaurant_id"] = rest["id"]
        dishes = menu.get("dishes", [])
        updates["candidate_dishes"] = dishes[:10]
        if dishes:
            updates["last_dish_id"] = dishes[0]["id"]

        status_note = "" if menu.get("orderable") else f"\nClosed: {menu.get('orderable_note')}"
        lines = [
            f"• {d['name']} — ₹{d['price']:.0f} ({d['veg_type']} · {_spice_label(d.get('spice_level'))}) [{d['id']}]"
            for d in dishes[:5]
        ]
        updates["assistant_reply"] = (
            f"Menu for {rest['name']} ({rest['id']}) — ★ {rest['rating']} · {rest['cuisine']}{status_note}\n\n"
            + ("\n".join(lines) if lines else "No dishes match your dietary & allergen filters.")
        )
        updates["tool_trace"] = trace
        return updates

    # --- 5. Add to cart (resolves dish ID, restaurant name/ID, ordinal, dish name, or last_dish_id) ---
    if intent == "add_to_cart":
        user_low = state.get("user_request", "").lower()
        cand_rests = state.get("candidate_restaurants") or []
        cand_dishes = state.get("candidate_dishes") or []
        dish_id = constraints.get("dish_id")

        # Resolve by restaurant_id or restaurant name mentioned in the message
        if not dish_id and cand_rests:
            for r in cand_rests:
                rid = str(r.get("id", "")).lower()
                rname = str(r.get("name", "")).lower()
                if (rid and rid in user_low) or (rname and rname in user_low):
                    r_dishes = r.get("matching_dishes") or []
                    if r_dishes:
                        dish_id = r_dishes[0]["id"]
                        break

        # Resolve by ordinal ("first"/"1st"/"pehla", "second"/"2nd"/"dusra", "third"/"3rd"/"teesra")
        if not dish_id and cand_dishes:
            ordinal_map = [
                (("first", "1st", "pehla", "pehle", "number 1"), 0),
                (("second", "2nd", "dusra", "doosra", "number 2"), 1),
                (("third", "3rd", "teesra", "number 3"), 2),
                (("fourth", "4th", "chautha", "number 4"), 3),
            ]
            for words, idx in ordinal_map:
                if any(w in user_low for w in words):
                    if idx < len(cand_dishes):
                        dish_id = cand_dishes[idx]["id"]
                    elif idx < len(cand_rests) and (cand_rests[idx].get("matching_dishes") or []):
                        dish_id = cand_rests[idx]["matching_dishes"][0]["id"]
                    break

        # Resolve by dish name mentioned in message against candidates
        if not dish_id and cand_dishes:
            for d in cand_dishes:
                dname = str(d.get("name", "")).lower()
                base = re.sub(r"\s*\([^)]*\)\s*$", "", dname).strip()
                if (dname and dname in user_low) or (len(base) >= 4 and base in user_low):
                    dish_id = d["id"]
                    break

        # Final fallback: last shown top match dish
        if not dish_id:
            dish_id = state.get("last_dish_id")

        # If user asked directly to add a named dish (e.g. via voice "Mere cart mein do paneer add kar do")
        # before searching, search via MCP first while preserving all diet/allergen/open guardrails!
        if not dish_id and constraints.get("dish_query"):
            auto_search_args: dict[str, Any] = {
                "city": constraints.get("city") or profile.get("city"),
                "query": constraints["dish_query"],
            }
            if constraints.get("diet"):
                auto_search_args["diet"] = constraints["diet"]
            if constraints.get("excluded_allergens"):
                auto_search_args["exclude_allergens"] = constraints["excluded_allergens"]
            if constraints.get("max_budget") is not None:
                auto_search_args["max_price"] = constraints["max_budget"]
            if constraints.get("max_delivery_time") is not None:
                auto_search_args["max_eta"] = constraints["max_delivery_time"]
            if constraints.get("min_spice") is not None:
                auto_search_args["min_spice"] = constraints["min_spice"]
            if constraints.get("max_spice") is not None:
                auto_search_args["max_spice"] = constraints["max_spice"]

            s_res, s_entry = _call_tool(state, "search_restaurants", auto_search_args)
            trace.append(s_entry)
            s_rests = s_res.get("restaurants") or []
            if s_rests:
                matched_dishes = s_rests[0].get("matching_dishes") or []
                if matched_dishes:
                    # Prefer exact substring match for the full spoken phrase if multiple variants exist
                    best_dish = matched_dishes[0]
                    for md in matched_dishes:
                        md_base = re.sub(r"\s*\([^)]*\)\s*$", "", md["name"]).strip().lower()
                        if md_base in user_low:
                            best_dish = md
                            break
                    dish_id = best_dish["id"]
                    updates["candidate_restaurants"] = s_rests
                    updates["candidate_dishes"] = matched_dishes
            else:
                updates["needs_clarification"] = True
                updates["assistant_reply"] = _localized_empty(
                    lang, auto_search_args["query"], auto_search_args.get("city")
                )
                updates["tool_trace"] = trace
                return updates

        qty = int(constraints.get("quantity") or 1)
        if not dish_id:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = "Which dish would you like to add to your cart?"
            updates["tool_trace"] = trace
            return updates

        cart, entry = _call_tool(state, "add_to_cart", {"dish_id": dish_id, "quantity": qty})
        trace.append(entry)
        if "error" in cart:
            updates["assistant_reply"] = f"I couldn't add {dish_id}: {cart.get('message')}"
            updates["tool_trace"] = trace
            return updates

        dish_name = dish_id
        dish_price = 0.0
        for ci in cart.get("items", []):
            if ci.get("dish_id") == dish_id:
                dish_name = ci.get("dish_name", dish_id)
                dish_price = float(ci.get("line_total", ci.get("unit_price", 0.0)))
                break

        updates["cart_summary"] = cart
        updates["last_dish_id"] = dish_id
        updates["last_restaurant_id"] = cart.get("restaurant_id")
        updates["approval_state"] = "none"
        updates["confirmation_id"] = None
        rest_name = cart.get("restaurant_name") or "the restaurant"

        if lang == "hi":
            updates["assistant_reply"] = (
                f"बढ़िया पसंद! मैंने {rest_name} से {dish_name} × {qty} (₹{dish_price:.0f}) आपके कार्ट में जोड़ दिया है।\n"
                "क्या आप और आइटम जोड़ना चाहेंगे या चेकआउट के लिए आगे बढ़ें?"
            )
        elif lang == "hinglish":
            updates["assistant_reply"] = (
                f"Badhiya choice! Maine {rest_name} se {dish_name} × {qty} (₹{dish_price:.0f}) aapke cart mein add kar diya hai.\n"
                "Kya aap aur items add karna chahenge ya checkout ke liye proceed karein?"
            )
        else:
            updates["assistant_reply"] = (
                f"Great choice! I've added {dish_name} × {qty} from {rest_name} to your cart.\n"
                "Would you like to add more items or proceed to checkout?"
            )
        updates["tool_trace"] = trace
        return updates

    # --- 6. Update quantity ("make it two" / "do quantity kar do") ---
    if intent == "update_qty":
        cart, v_entry = _call_tool(state, "view_cart")
        trace.append(v_entry)
        items = cart.get("items") or []
        if not items:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = (
                "Aapka cart abhi empty hai — pehle koi dish add karein!"
                if lang == "hinglish"
                else "Your cart is empty right now — which dish would you like to order?"
            )
            updates["tool_trace"] = trace
            return updates

        last_item = items[-1]
        if "ek aur" in state.get("user_request", "").lower() or "one more" in state.get("user_request", "").lower():
            delta = 1
            target_qty = int(last_item["quantity"]) + 1
        else:
            target_qty = int(constraints.get("quantity") or 2)
            delta = target_qty - int(last_item["quantity"])

        if delta > 0:
            cart, a_entry = _call_tool(state, "add_to_cart", {"dish_id": last_item["dish_id"], "quantity": delta})
            trace.append(a_entry)
            updates["cart_summary"] = cart
            updates["approval_state"] = "none"
            updates["confirmation_id"] = None
            follow = (
                "Kya aap aur items add karna chahenge ya checkout ke liye proceed karein?"
                if lang == "hinglish"
                else "क्या आप और आइटम जोड़ना चाहेंगे या चेकआउट के लिए आगे बढ़ना चाहेंगे?"
                if lang == "hi"
                else "Would you like to add more items or proceed to checkout?"
            )
            updates["assistant_reply"] = (
                f"Cart updated successfully!\n"
                f"• {last_item['dish_name']} × {target_qty}\n"
                f"• Updated cart total: ₹{cart['total']:.2f}\n"
                f"{follow}"
            )
        else:
            updates["assistant_reply"] = (
                f"You currently have {last_item['quantity']}× {last_item['dish_name']} in your cart."
            )
        updates["tool_trace"] = trace
        return updates

    # --- 7. Remove item ---
    if intent == "remove_item":
        cart, v_entry = _call_tool(state, "view_cart")
        trace.append(v_entry)
        if not cart.get("items"):
            updates["assistant_reply"] = "Your cart is already empty."
        else:
            updates["assistant_reply"] = (
                "Use the − button in the Cart panel to remove an item, or tell me what less spicy dish you'd like instead."
            )
        updates["tool_trace"] = trace
        return updates

    # --- 8. Preview order ---
    if intent == "preview_order":
        prev, entry = _call_tool(state, "preview_order")
        trace.append(entry)
        if "error" in prev:
            updates["assistant_reply"] = f"Couldn't preview your order: {prev.get('message')}"
            updates["tool_trace"] = trace
            return updates

        updates["confirmation_id"] = prev["confirmation_id"]
        updates["requires_high_value_approval"] = bool(prev.get("requires_high_value_approval"))
        updates["approval_state"] = (
            "awaiting_high_value" if prev.get("requires_high_value_approval") else "awaiting_approval"
        )
        updates["cart_summary"] = prev
        lines = [f"• {i['quantity']}× {i['dish_name']} — ₹{i['line_total']:.2f}" for i in prev["items"]]
        hv_warn = (
            "\nHigh-value order (>₹2,000): Explicit secondary confirmation is required to proceed."
            if prev.get("requires_high_value_approval")
            else ""
        )
        updates["assistant_reply"] = (
            f"Order Preview — {prev['restaurant_name']}\n"
            + "\n".join(lines)
            + f"\nItem Total: ₹{prev['subtotal']:.2f} · Delivery Fee: ₹{prev['delivery_fee']:.2f} · "
            + f"GST & Charges: ₹{prev['taxes']:.2f}\nTo Pay: ₹{prev['total']:.2f}\n"
            + f"Estimated Delivery: ~{prev['estimated_eta_minutes']} min{hv_warn}\n"
            + "Review your bill and click \"Yes, Place Order\" to confirm."
        )
        updates["tool_trace"] = trace
        return updates

    # --- 9. Confirm & place order ---
    if intent in ("confirm_order", "confirm_high_value"):
        conf_id = state.get("confirmation_id")
        if not conf_id:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = (
                "I need to show you an order preview first before placing an order. Click \"Order Place\" to review."
            )
            updates["tool_trace"] = trace
            return updates

        high_val = intent == "confirm_high_value"
        order, entry = _call_tool(
            state,
            "place_order",
            {"confirmation_id": conf_id, "high_value_confirmed": high_val},
        )
        trace.append(entry)
        if "error" in order:
            if order["error"] == "high_value_approval_required":
                updates["approval_state"] = "awaiting_high_value"
                updates["assistant_reply"] = (
                    "This order exceeds ₹2,000. Please reply \"confirm high value order\" "
                    "to provide the required second explicit approval."
                )
            else:
                updates["assistant_reply"] = f"Order could not be placed: {order.get('message')}"
            updates["tool_trace"] = trace
            return updates

        updates["confirmation_id"] = None
        updates["approval_state"] = "placed"
        updates["last_order_id"] = order["id"]
        updates["assistant_reply"] = (
            f"Order placed successfully!\n"
            f"Order ID: {order['id']}\n"
            f"Status: {order['status']} · Total Paid: ₹{order['total']:.2f}"
        )
        updates["tool_trace"] = trace
        return updates

    # --- 10. Track order ---
    if intent == "track_order":
        oid = constraints.get("order_id") or state.get("last_order_id")
        if not oid:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = "Please share your order ID so I can check its status."
            updates["tool_trace"] = trace
            return updates
        order, entry = _call_tool(state, "track_order", {"order_id": oid})
        trace.append(entry)
        if "error" in order:
            updates["assistant_reply"] = f"Couldn't find that order: {order.get('message')}"
        else:
            updates["last_order_id"] = order["id"]
            updates["assistant_reply"] = (
                f"Order {order['id']} is currently {order['status']} "
                f"(Total: ₹{order['total']:.2f})."
            )
        updates["tool_trace"] = trace
        return updates

    # --- 11. Cancel order ---
    if intent == "cancel_order":
        oid = constraints.get("order_id") or state.get("last_order_id")
        if not oid:
            updates["needs_clarification"] = True
            updates["assistant_reply"] = "Which order ID would you like to cancel?"
            updates["tool_trace"] = trace
            return updates
        order, entry = _call_tool(state, "cancel_order", {"order_id": oid, "reason": "User requested via Genie"})
        trace.append(entry)
        if "error" in order:
            updates["assistant_reply"] = f"Couldn't cancel order: {order.get('message')}"
        else:
            updates["assistant_reply"] = f"Order {order['id']} has been CANCELLED."
        updates["tool_trace"] = trace
        return updates

    updates["assistant_reply"] = "How can I help you order today?"
    updates["tool_trace"] = trace
    return updates
