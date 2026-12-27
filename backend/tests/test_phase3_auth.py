"""Phase 3 tests: /api/eval/token, Bearer auth, user isolation, profile CRUD, Google OAuth."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security.google_auth import GoogleAuthError, VerifiedGoogleIdentity  # noqa: E402

client = TestClient(app)


@pytest.fixture
def created_user_ids() -> list[str]:
    ids: list[str] = []
    yield ids
    if ids:
        with SessionLocal() as db:
            for uid in ids:
                user = db.get(User, uid)
                if user is not None:
                    db.delete(user)
            db.commit()


def test_health() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_eval_token_contract_and_isolation(created_user_ids: list[str]) -> None:
    # Create User A (veg, peanut allergen, Bengaluru, budget 300)
    res_a = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["Peanut", "peanut", " DAIRY "],
            "city": "Bengaluru",
            "budget": 300,
        },
    )
    assert res_a.status_code == 200
    body_a = res_a.json()
    assert list(body_a.keys()) == ["token"]
    token_a = body_a["token"]

    # Create User B (jain, gluten allergen, Mumbai, budget 500)
    res_b = client.post(
        "/api/eval/token",
        json={
            "diet": "jain",
            "allergens": ["gluten"],
            "city": "Mumbai",
            "budget": 500,
        },
    )
    assert res_b.status_code == 200
    token_b = res_b.json()["token"]
    assert token_a != token_b

    # Verify User A identity & normalized profile
    me_a = client.get("/api/users/me", headers={"Authorization": f"Bearer {token_a}"})
    assert me_a.status_code == 200
    data_a = me_a.json()
    created_user_ids.append(data_a["id"])
    assert data_a["is_eval"] is True
    assert data_a["profile"]["diet"] == "veg"
    assert data_a["profile"]["allergens"] == ["dairy", "peanut"]
    assert data_a["profile"]["city"] == "Bengaluru"
    assert data_a["profile"]["default_budget"] == 300.0

    # Verify User B identity
    me_b = client.get("/api/users/me", headers={"Authorization": f"Bearer {token_b}"})
    assert me_b.status_code == 200
    data_b = me_b.json()
    created_user_ids.append(data_b["id"])
    assert data_a["id"] != data_b["id"]
    assert data_b["profile"]["diet"] == "jain"
    assert data_b["profile"]["city"] == "Mumbai"

    # Update User A profile and confirm User B is completely unaffected
    upd_a = client.put(
        "/api/users/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"city": "Pune", "diet": "eggetarian", "default_budget": 450},
    )
    assert upd_a.status_code == 200
    assert upd_a.json()["city"] == "Pune"
    assert upd_a.json()["diet"] == "eggetarian"
    assert upd_a.json()["default_budget"] == 450.0

    me_b_after = client.get("/api/users/me", headers={"Authorization": f"Bearer {token_b}"})
    assert me_b_after.status_code == 200
    assert me_b_after.json()["profile"]["city"] == "Mumbai"
    assert me_b_after.json()["profile"]["diet"] == "jain"
    assert me_b_after.json()["profile"]["default_budget"] == 500.0


@pytest.mark.parametrize(
    "payload",
    [
        {"diet": "vegan", "allergens": [], "city": "Bengaluru"},
        {"diet": "veg", "allergens": [], "city": ""},
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": -50},
        {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 0},
    ],
)
def test_eval_token_rejects_invalid_payloads(payload: dict) -> None:
    res = client.post("/api/eval/token", json=payload)
    assert res.status_code == 422


def test_missing_and_invalid_tokens_rejected() -> None:
    assert client.get("/api/users/me").status_code == 401
    assert client.put("/api/users/profile", json={"city": "Delhi"}).status_code == 401
    assert (
        client.get("/api/users/me", headers={"Authorization": "Bearer not-a-valid-token"}).status_code
        == 401
    )
    assert (
        client.get("/api/users/me", headers={"Authorization": "Token abc"}).status_code == 401
    )


def test_google_auth_rejects_invalid_token() -> None:
    with patch(
        "app.api.auth.verify_google_id_token",
        side_effect=GoogleAuthError("Invalid or expired Google ID token."),
    ):
        res = client.post("/api/auth/google", json={"id_token": "bad-token"})
    assert res.status_code == 401


def test_google_auth_valid_sets_httponly_cookie(created_user_ids: list[str]) -> None:
    fake_identity = VerifiedGoogleIdentity(
        google_id="google-sub-test-phase3",
        email="phase3-test-user@example.com",
        name="Phase Three User",
    )
    with patch("app.api.auth.verify_google_id_token", return_value=fake_identity):
        res = client.post("/api/auth/google", json={"id_token": "valid-google-id-token"})

    assert res.status_code == 200
    body = res.json()
    user_id = body["user"]["id"]
    created_user_ids.append(user_id)
    assert body["user"]["email"] == "phase3-test-user@example.com"
    assert body["user"]["is_eval"] is False

    set_cookie = res.headers.get("set-cookie", "").lower()
    assert "twiggy_session=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    # Cookie-based session works on /api/users/me
    me = client.get("/api/users/me")
    assert me.status_code == 200
    assert me.json()["id"] == user_id

    # Logout clears session cookie
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
