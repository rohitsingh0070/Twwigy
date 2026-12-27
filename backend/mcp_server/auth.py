"""Bearer-token authentication middleware and context for the remote MCP server.

Security rule:
- Identity is ALWAYS resolved from the HTTP `Authorization: Bearer <token>` header.
- Never accept `user_id` as an MCP tool argument.
"""

from __future__ import annotations

import json
from contextvars import ContextVar

from starlette.types import ASGIApp, Receive, Scope, Send

from app.database.session import SessionLocal
from app.models import ToolExecutionLog, User
from app.security.tokens import TokenError, verify_mcp_bearer_token, verify_session_token
from app.services.api_token_service import (
    ApiTokenError,
    is_api_token,
    verify_and_touch_api_token,
)

_current_user_id: ContextVar[str | None] = ContextVar("mcp_current_user_id", default=None)


def get_authenticated_user_id() -> str:
    """Return the verified user_id for the current MCP request."""
    user_id = _current_user_id.get()
    if not user_id:
        raise PermissionError("Authentication required: valid Bearer token missing.")
    return user_id


def set_authenticated_user_id(user_id: str):
    """Set the authenticated user_id for the current execution context."""
    return _current_user_id.set(user_id)


def reset_authenticated_user_id(token) -> None:
    _current_user_id.reset(token)


def log_tool_execution(
    *,
    user_id: str,
    tool_name: str,
    status: str,
    duration_ms: int,
    conversation_id: str | None = None,
) -> None:
    """Persist non-secret MCP tool execution trace into tool_execution_logs."""
    try:
        with SessionLocal() as db:
            db.add(
                ToolExecutionLog(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    tool_name=tool_name,
                    status=status,
                    duration_ms=max(0, int(duration_ms)),
                )
            )
            db.commit()
    except Exception:
        # Telemetry logging must never crash a valid commerce operation.
        pass


async def _send_json_error(send: Send, status_code: int, detail: str) -> None:
    body = json.dumps({"error": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPBearerAuthMiddleware:
    """ASGI middleware authenticating every HTTP request to /mcp via Bearer token."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Allow CORS preflight without token
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_raw = headers.get(b"authorization", b"").decode("latin-1").strip()
        if not auth_raw:
            await _send_json_error(send, 401, "Missing Authorization: Bearer <token> header.")
            return

        parts = auth_raw.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            await _send_json_error(
                send, 401, "Invalid Authorization header format. Expected 'Bearer <token>'."
            )
            return

        raw_token = parts[1].strip()
        if is_api_token(raw_token):
            with SessionLocal() as db:
                try:
                    token_row = verify_and_touch_api_token(db, raw_token)
                except ApiTokenError as exc:
                    await _send_json_error(send, 401, str(exc))
                    return
                user_id = token_row.user_id
                exists = db.get(User, user_id) is not None
            if not exists:
                await _send_json_error(send, 401, "User for token no longer exists.")
                return
        else:
            try:
                claims = verify_mcp_bearer_token(raw_token)
            except TokenError:
                try:
                    claims = verify_session_token(raw_token)
                except TokenError as exc:
                    await _send_json_error(send, 401, str(exc))
                    return

            user_id = str(claims["sub"])
            with SessionLocal() as db:
                exists = db.get(User, user_id) is not None
            if not exists:
                await _send_json_error(send, 401, "User for token no longer exists.")
                return

        ctx_token = set_authenticated_user_id(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_authenticated_user_id(ctx_token)
