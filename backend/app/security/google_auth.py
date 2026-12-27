"""Server-side Google OAuth 2.0 / OIDC ID token verification."""

from __future__ import annotations

from dataclasses import dataclass

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from .config import get_google_client_id


class GoogleAuthError(ValueError):
    """Raised when Google ID token verification fails or is misconfigured."""


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    google_id: str
    email: str
    name: str


def verify_google_id_token(token: str) -> VerifiedGoogleIdentity:
    """Verify a Google ID token on the server and extract trusted identity claims.

    Never trust user IDs or emails supplied directly by the browser without
    passing through this cryptographic verification.
    """
    client_id = get_google_client_id()
    if not client_id:
        raise GoogleAuthError("GOOGLE_CLIENT_ID is not configured on the server.")

    if not token or not token.strip():
        raise GoogleAuthError("Missing Google ID token.")

    try:
        idinfo = id_token.verify_oauth2_token(
            token.strip(),
            google_requests.Request(),
            audience=client_id,
        )
    except Exception as exc:
        raise GoogleAuthError("Invalid or expired Google ID token.") from exc

    if idinfo.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise GoogleAuthError("Invalid Google token issuer.")

    google_id = idinfo.get("sub")
    email = idinfo.get("email")
    email_verified = idinfo.get("email_verified", False)
    if not google_id or not email or not email_verified:
        raise GoogleAuthError("Google account must include a verified email.")

    name = str(idinfo.get("name") or email.split("@")[0]).strip()
    return VerifiedGoogleIdentity(google_id=str(google_id), email=str(email).lower(), name=name)
