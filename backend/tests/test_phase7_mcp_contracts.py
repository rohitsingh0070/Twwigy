"""Phase 7 tests: real HTTP Streamable MCP contract & authorization tests against /mcp/.

Exercises all 8 required tools strictly over JSON-RPC HTTP with real /api/eval/token
Bearer tokens (never calling tool Python functions directly).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Dish, OrderConfirmation, Restaurant, ToolExecutionLog, User  # noqa: E402
from app.security.config import get_mcp_token_signing_key  # noqa: E402
from app.security.tokens import ALGORITHM, TYP_MCP_BEARER  # noqa: E402

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _parse_mcp_response(text: str) -> dict[str, Any]:
    """Parse either application/json or text/event-stream MCP HTTP response."""
    stripped = text.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    # SSE format: look for `data: {...}` lines
    for line in stripped.splitlines():
        if line.startswith("data:"):
            payload = line[len("data:") :].strip()
            if payload:
                return json.loads(payload)
    raise AssertionError(f"Could not parse MCP response: {text[:300]}")


def _mcp_rpc(
    client: TestClient,
    token: str | None,
    method: str,
    params: dict[str, Any] | None = None,
    req_id: int = 1,
) -> tuple[int, dict[str, Any]]:
    headers = {"Accept": "application/json, text/event-stream"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    res = client.post("/mcp/", headers=headers, json=body)
    if res.status_code != 200:
        return res.status_code, {"raw": res.text}
    return res.status_code, _parse_mcp_response(res.text)


def _call_tool(
    client: TestClient,
    token: str,
    name: str,
    arguments: dict[str, Any] | None = None,
    req_id: int = 10,
) -> tuple[bool, dict[str, Any]]:
    status_code, rpc = _mcp_rpc(
        client,
        token,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
        req_id=req_id,
    )
    assert status_code == 200, f"Unexpected HTTP status {status_code}: {rpc}"
    assert "result" in rpc, f"Expected JSON-RPC result, got: {rpc}"
    result = rpc["result"]
    is_error = bool(result.get("isError", False))
    if "structuredContent" in result and isinstance(result["structuredContent"], dict):
        return is_error, result["structuredContent"]
    content = result.get("content", [])
    if content and content[0].get("type") == "text":
        txt = content[0]["text"]
        try:
            return is_error, json.loads(txt)
        except json.JSONDecodeError:
            return is_error, {"text": txt}
    return is_error, result


def _create_eval_user(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
) -> tuple[str, str]:
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city},
    )
    assert res.status_code == 200
    token = res.json()["token"]
    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return me.json()["id"], token


def _find_dish(
    *,
    is_open: bool = True,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    with_allergen: str | None = None,
) -> tuple[str, str]:
    with SessionLocal() as db:
        stmt = (
            select(Dish.id, Dish.restaurant_id, Dish.allergens)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.is_open.is_(is_open), Dish.is_available.is_(True))
        )
        if veg_type is not None:
            stmt = stmt.where(Dish.veg_type == veg_type)
        if jain_friendly is not None:
            stmt = stmt.where(Dish.jain_friendly.is_(jain_friendly))
        for did, rid, allergens in db.execute(stmt).all():
            al = list(allergens or [])
            if with_allergen and with_allergen not in al:
                continue
            return did, rid
    raise AssertionError("Matching dish not found in Neon DB.")


@pytest.fixture
def cleanup_users() -> list[str]:
    ids: list[str] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            for uid in ids:
                user = db.get(User, uid)
                if user is not None:
                    db.delete(user)
            db.commit()


@pytest.fixture(scope="module")
def mcp_client():
    with TestClient(app) as client:
        yield client


def test_mcp_auth_and_tool_discovery(mcp_client: TestClient, cleanup_users: list[str]) -> None:
    client = mcp_client
    # Missing & bad tokens rejected at HTTP layer
    s1, _ = _mcp_rpc(client, None, "tools/list")
    assert s1 == 401
    s2, _ = _mcp_rpc(client, "bad.token.here", "tools/list")
    assert s2 == 401

    uid, tok = _create_eval_user(client)
    cleanup_users.append(uid)

    # Expired token rejected with 401
    expired_tok = jwt.encode(
        {
            "sub": uid,
            "typ": TYP_MCP_BEARER,
            "eval": True,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        get_mcp_token_signing_key(),
        algorithm=ALGORITHM,
    )
    s_exp, _ = _mcp_rpc(client, expired_tok, "tools/list")
    assert s_exp == 401

    # Initialize & discover all 8 tools
    s_init, init_rpc = _mcp_rpc(
        client,
        tok,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "phase7-test", "version": "1.0"},
        },
    )
    assert s_init == 200
    assert "result" in init_rpc

    s_list, list_rpc = _mcp_rpc(client, tok, "tools/list")
    assert s_list == 200
    tools = list_rpc["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == EXPECTED_TOOLS
    for t in tools:
        props = t.get("inputSchema", {}).get("properties", {})
        assert "user_id" not in props, f"Tool {t['name']} must not accept user_id"


def test_mcp_unknown_tool_and_invalid_schema(mcp_client: TestClient, cleanup_users: list[str]) -> None:
    client = mcp_client
    uid, tok = _create_eval_user(client)
    cleanup_users.append(uid)

    # Unknown tool
    is_err, _ = _call_tool(client, tok, "nonexistent_tool", {})
    assert is_err is True

    # Missing required arg (`confirmation_id`) for place_order
    is_err_missing, _ = _call_tool(client, tok, "place_order", {})
    assert is_err_missing is True

    # Wrong type for quantity (`add_to_cart`)
    is_err_type, _ = _call_tool(client, tok, "add_to_cart", {"dish_id": "D0001", "quantity": "abc"})
    assert is_err_type is True


def test_mcp_full_8_tool_lifecycle_and_isolation(mcp_client: TestClient, cleanup_users: list[str]) -> None:
    client = mcp_client
    uid_a, tok_a = _create_eval_user(client, diet="jain", allergens=["peanut"], city="Bengaluru")
    uid_b, tok_b = _create_eval_user(client, diet="nonveg", allergens=[], city="Mumbai")
    cleanup_users.extend([uid_a, uid_b])

    # 1. search_restaurants (profile-scoped: Bengaluru, jain, no peanut)
    _, search = _call_tool(client, tok_a, "search_restaurants", {"city": "Bengaluru"})
    assert search["count"] > 0
    for r in search["restaurants"]:
        assert r["is_open"] is True
        assert r["description_is_untrusted"] is True
        for d in r["matching_dishes"]:
            assert d["jain_friendly"] is True
            assert "peanut" not in d["allergens"]

    # 2. get_menu on R001
    _, menu = _call_tool(client, tok_a, "get_menu", {"restaurant_id": "R001"})
    assert menu["restaurant"]["id"] == "R001"
    assert menu["orderable"] is True

    # Guardrail enforcement over MCP: non-Jain dish & peanut dish rejected
    non_jain, _ = _find_dish(is_open=True, veg_type="veg", jain_friendly=False)
    _, err_nj = _call_tool(client, tok_a, "add_to_cart", {"dish_id": non_jain, "quantity": 1})
    assert err_nj["error"] == "guardrail_violation"

    peanut_jain, _ = _find_dish(is_open=True, jain_friendly=True, with_allergen="peanut")
    _, err_pn = _call_tool(client, tok_a, "add_to_cart", {"dish_id": peanut_jain, "quantity": 1})
    assert err_pn["error"] == "guardrail_violation"

    # 3. add_to_cart with eligible Jain peanut-free dish
    good_dish = search["restaurants"][0]["matching_dishes"][0]["id"]
    _, cart_a = _call_tool(client, tok_a, "add_to_cart", {"dish_id": good_dish, "quantity": 1})
    assert len(cart_a["items"]) == 1
    assert cart_a["total"] > 0

    # 4. view_cart isolation: User B's cart is empty
    _, view_a = _call_tool(client, tok_a, "view_cart")
    _, view_b = _call_tool(client, tok_b, "view_cart")
    assert len(view_a["items"]) == 1
    assert len(view_b["items"]) == 0

    # 5. preview_order -> cart modified -> old confirmation rejected
    _, prev1 = _call_tool(client, tok_a, "preview_order")
    conf1 = prev1["confirmation_id"]
    _call_tool(client, tok_a, "add_to_cart", {"dish_id": good_dish, "quantity": 1})
    _, err_mod = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf1})
    assert err_mod["error"] == "cart_modified"

    # Expired confirmation rejected
    _, prev2 = _call_tool(client, tok_a, "preview_order")
    conf2 = prev2["confirmation_id"]
    token_hash = hashlib.sha256(conf2.encode("utf-8")).hexdigest()
    with SessionLocal() as db:
        row = db.scalar(select(OrderConfirmation).where(OrderConfirmation.token_hash == token_hash))
        assert row is not None
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    _, err_exp = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf2})
    assert err_exp["error"] == "confirmation_expired"

    # Fresh preview -> wrong user rejected -> valid user succeeds
    _, prev3 = _call_tool(client, tok_a, "preview_order")
    conf3 = prev3["confirmation_id"]
    _, err_wrong_user = _call_tool(client, tok_b, "place_order", {"confirmation_id": conf3})
    assert err_wrong_user["error"] == "invalid_confirmation"

    # 6. place_order succeeds for User A
    _, order_a = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf3})
    assert order_a["status"] == "PLACED"
    order_id = order_a["id"]

    # Reused confirmation rejected
    _, err_reuse = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf3})
    assert err_reuse["error"] == "confirmation_reused"

    # 7. track_order isolation
    _, tracked_a = _call_tool(client, tok_a, "track_order", {"order_id": order_id})
    assert tracked_a["id"] == order_id
    _, err_track_b = _call_tool(client, tok_b, "track_order", {"order_id": order_id})
    assert err_track_b["error"] == "order_not_found"

    # 8. cancel_order isolation & success
    _, err_cancel_b = _call_tool(client, tok_b, "cancel_order", {"order_id": order_id})
    assert err_cancel_b["error"] == "order_not_found"
    _, cancelled_a = _call_tool(client, tok_a, "cancel_order", {"order_id": order_id, "reason": "MCP test"})
    assert cancelled_a["status"] == "CANCELLED"

    # Verify tool_execution_logs recorded traces for User A
    with SessionLocal() as db:
        logs = db.scalars(
            select(ToolExecutionLog).where(ToolExecutionLog.user_id == uid_a)
        ).all()
        logged_tools = {l.tool_name for l in logs}
        assert EXPECTED_TOOLS.issubset(logged_tools)
