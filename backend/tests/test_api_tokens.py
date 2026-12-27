"""Comprehensive tests for MCP & API Bearer Token management and /mcp authentication."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.session import SessionLocal
from app.main import app
from app.models import ApiToken, User, UserProfile
from app.services.api_token_service import hash_api_token


@pytest.fixture(scope="module")
def mcp_client():
    """Single module-scoped TestClient because mcp 2.4.1 session manager runs once."""
    with TestClient(app) as client:
        yield client


def _create_eval_user(client: TestClient, name: str) -> tuple[str, str]:
    res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "name": name},
    )
    assert res.status_code == 200, res.text
    token = res.json()["token"]
    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    return token, me.json()["id"]


def _cleanup_user(user_id: str) -> None:
    with SessionLocal() as db:
        db.query(ApiToken).filter(ApiToken.user_id == user_id).delete()
        db.query(UserProfile).filter(UserProfile.user_id == user_id).delete()
        db.query(User).filter(User.id == user_id).delete()
        db.commit()


def _mcp_rpc(client: TestClient, bearer: str, method: str, params: dict | None = None, req_id: int = 1):
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    return client.post(
        "/mcp/",
        headers={
            "Authorization": f"Bearer {bearer}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        content=json.dumps(payload),
    )


def _parse_mcp_body(res) -> dict:
    ct = res.headers.get("content-type", "")
    if "text/event-stream" in ct:
        for line in res.text.splitlines():
            if line.startswith("data: "):
                return json.loads(line[6:])
    return res.json()


def test_api_token_full_lifecycle_and_mcp_auth(mcp_client: TestClient) -> None:
    jwt_a, user_a_id = _create_eval_user(mcp_client, "Token User A")
    jwt_b, user_b_id = _create_eval_user(mcp_client, "Token User B")

    try:
        headers_a = {"Authorization": f"Bearer {jwt_a}"}
        headers_b = {"Authorization": f"Bearer {jwt_b}"}

        # 1. Generate two unique tokens (30 days and Never)
        r1 = mcp_client.post(
            "/api/tokens",
            headers=headers_a,
            json={"label": "Claude Code", "expires_in_days": 30},
        )
        assert r1.status_code == 201, r1.text
        d1 = r1.json()
        raw_t1 = d1["token"]
        t1_id = d1["id"]
        assert raw_t1.startswith("twg_live_")
        assert d1["status"] == "active"
        assert d1["expires_at"] is not None
        assert raw_t1 in d1["claude_code_config"]
        assert d1["mcp_url"].endswith("/mcp/")
        assert d1["cursor_config"]["mcpServers"]["twiggy-genie"]["headers"]["Authorization"] == f"Bearer {raw_t1}"

        r2 = mcp_client.post(
            "/api/tokens",
            headers=headers_a,
            json={"label": "Never Expires", "expires_in_days": None},
        )
        assert r2.status_code == 201, r2.text
        d2 = r2.json()
        raw_t2 = d2["token"]
        t2_id = d2["id"]
        assert raw_t2 != raw_t1
        assert d2["expires_at"] is None

        # 2. Verify only SHA-256 hash is stored in Neon PostgreSQL (never plaintext)
        with SessionLocal() as db:
            row = db.get(ApiToken, t1_id)
            assert row is not None
            assert row.token_hash == hash_api_token(raw_t1)
            assert raw_t1 not in row.token_hash
            assert raw_t1 not in row.token_prefix

        # 3. Listing never leaks plaintext token or token_hash
        list_a = mcp_client.get("/api/tokens", headers=headers_a)
        assert list_a.status_code == 200
        items = list_a.json()
        assert len(items) == 2
        for item in items:
            assert "token" not in item
            assert "token_hash" not in item

        # 4. User isolation: User B cannot view or revoke User A's token
        assert mcp_client.get(f"/api/tokens/{t1_id}", headers=headers_b).status_code == 404
        assert mcp_client.delete(f"/api/tokens/{t1_id}", headers=headers_b).status_code == 404
        assert mcp_client.get("/api/tokens", headers=headers_b).json() == []

        # 5. Live MCP authentication using twg_live_ token updates last_used_at
        init_res = _mcp_rpc(
            mcp_client,
            raw_t1,
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest-mcp-inspector", "version": "1.0.0"},
            },
        )
        assert init_res.status_code == 200, init_res.text

        tools_res = _mcp_rpc(mcp_client, raw_t1, "tools/list", {})
        assert tools_res.status_code == 200, tools_res.text
        body = _parse_mcp_body(tools_res)
        tool_names = {t["name"] for t in body["result"]["tools"]}
        assert "search_restaurants" in tool_names
        assert "view_cart" in tool_names

        # Check last_used_at updated
        meta_after = mcp_client.get(f"/api/tokens/{t1_id}", headers=headers_a).json()
        assert meta_after["last_used_at"] is not None

        # Check REST API authentication with the same twg_live_ token
        me_via_tok = mcp_client.get("/api/users/me", headers={"Authorization": f"Bearer {raw_t1}"})
        assert me_via_tok.status_code == 200
        assert me_via_tok.json()["id"] == user_a_id

        # 6. Invalid token rejection on REST and MCP
        bad_tok = f"twg_live_{uuid.uuid4().hex}invalid"
        assert mcp_client.get("/api/users/me", headers={"Authorization": f"Bearer {bad_tok}"}).status_code == 401
        assert _mcp_rpc(mcp_client, bad_tok, "tools/list", {}).status_code == 401

        # 7. Expired token rejection on REST and MCP
        with SessionLocal() as db:
            row2 = db.get(ApiToken, t2_id)
            row2.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()
        assert mcp_client.get(f"/api/tokens/{t2_id}", headers=headers_a).json()["status"] == "expired"
        assert mcp_client.get("/api/users/me", headers={"Authorization": f"Bearer {raw_t2}"}).status_code == 401
        assert _mcp_rpc(mcp_client, raw_t2, "tools/list", {}).status_code == 401

        # 8. Revoked token rejection on REST and MCP
        rev = mcp_client.delete(f"/api/tokens/{t1_id}", headers=headers_a)
        assert rev.status_code == 200
        assert rev.json()["status"] == "revoked"
        assert mcp_client.get("/api/users/me", headers={"Authorization": f"Bearer {raw_t1}"}).status_code == 401
        assert _mcp_rpc(mcp_client, raw_t1, "tools/list", {}).status_code == 401
    finally:
        _cleanup_user(user_a_id)
        _cleanup_user(user_b_id)
