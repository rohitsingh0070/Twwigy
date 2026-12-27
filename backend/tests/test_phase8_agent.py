"""Phase 8 tests: multi-turn Genie LangGraph agent routing through MCP tools."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402

client = TestClient(app)


def _create_eval_user(diet: str = "veg", allergens: list[str] | None = None, city: str = "Bengaluru") -> tuple[str, str]:
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city},
    )
    assert res.status_code == 200
    token = res.json()["token"]
    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return me.json()["id"], token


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


def test_agent_clarifies_ambiguous_request(cleanup_users: list[str]) -> None:
    uid, tok = _create_eval_user(diet="veg", allergens=[], city="Delhi")
    cleanup_users.append(uid)
    hdr = {"Authorization": f"Bearer {tok}"}

    res = client.post("/api/chat", headers=hdr, json={"message": "something nice"})
    assert res.status_code == 200
    body = res.json()
    assert body["needs_clarification"] is True
    assert body["intent"] == "clarify"
    assert "?" in body["reply"]


def test_agent_multiturn_order_via_mcp_and_isolation(cleanup_users: list[str]) -> None:
    uid_a, tok_a = _create_eval_user(diet="veg", allergens=["peanut"], city="Bengaluru")
    uid_b, tok_b = _create_eval_user(diet="nonveg", allergens=[], city="Mumbai")
    cleanup_users.extend([uid_a, uid_b])
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Turn 1: Discover
    t1 = client.post(
        "/api/chat",
        headers=hdr_a,
        json={"message": "order something spicy under 350 that arrives in 45 minutes, no peanuts"},
    )
    assert t1.status_code == 200
    b1 = t1.json()
    conv_id = b1["conversation_id"]
    assert any(tr["tool"] == "search_restaurants" and tr["status"] == "completed" for tr in b1["tool_trace"])
    assert len(b1["candidate_dishes"]) > 0
    for d in b1["candidate_dishes"]:
        assert d["veg_type"] == "veg"
        assert "peanut" not in d["allergens"]

    # Turn 2: Add remembered dish
    t2 = client.post("/api/chat", headers=hdr_a, json={"conversation_id": conv_id, "message": "add it"})
    assert t2.status_code == 200
    b2 = t2.json()
    assert any(tr["tool"] == "add_to_cart" and tr["status"] == "completed" for tr in b2["tool_trace"])
    assert b2["cart_summary"]["items"][0]["quantity"] == 1

    # Turn 3: Multi-turn edit "make it two"
    t3 = client.post("/api/chat", headers=hdr_a, json={"conversation_id": conv_id, "message": "make it two"})
    assert t3.status_code == 200
    b3 = t3.json()
    assert b3["cart_summary"]["items"][0]["quantity"] == 2

    # Turn 4: Preview checkout (never auto-places!)
    t4 = client.post("/api/chat", headers=hdr_a, json={"conversation_id": conv_id, "message": "preview checkout"})
    assert t4.status_code == 200
    b4 = t4.json()
    assert b4["approval_state"] in ("awaiting_approval", "awaiting_high_value")
    assert "confirmation_id" not in b4  # Secret confirmation_id kept server-side in checkpoint
    assert any(tr["tool"] == "preview_order" and tr["status"] == "completed" for tr in b4["tool_trace"])

    # Turn 5: Explicit approval places order
    t5 = client.post("/api/chat", headers=hdr_a, json={"conversation_id": conv_id, "message": "yes, place order"})
    assert t5.status_code == 200
    b5 = t5.json()
    assert b5["approval_state"] == "placed"
    assert b5["last_order_id"] is not None
    assert any(tr["tool"] == "place_order" and tr["status"] == "completed" for tr in b5["tool_trace"])

    # Turn 6: Track order using remembered last_order_id
    t6 = client.post("/api/chat", headers=hdr_a, json={"conversation_id": conv_id, "message": "track my order"})
    assert t6.status_code == 200
    b6 = t6.json()
    assert "PLACED" in b6["reply"]
    assert any(tr["tool"] == "track_order" and tr["status"] == "completed" for tr in b6["tool_trace"])

    # Cross-user isolation: User B cannot read or post into User A's conversation
    assert client.get(f"/api/chat/conversations/{conv_id}/messages", headers=hdr_b).status_code == 404
    assert client.post("/api/chat", headers=hdr_b, json={"conversation_id": conv_id, "message": "hi"}).status_code == 404

    # Persisted messages count (6 user + 6 assistant = 12)
    msgs = client.get(f"/api/chat/conversations/{conv_id}/messages", headers=hdr_a)
    assert msgs.status_code == 200
    assert len(msgs.json()) == 12
