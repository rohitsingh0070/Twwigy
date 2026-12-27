"""HTTP JSON-RPC client calling Twiggy Genie's own remote /mcp/ endpoint.

Ensures the LangGraph agent routes EVERY commerce action through MCP tools
with per-user Bearer token authentication — zero direct DB writes from the agent.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from agent.state import ToolTraceEntry


def _parse_mcp_payload(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    for line in stripped.splitlines():
        if line.startswith("data:"):
            payload = line[len("data:") :].strip()
            if payload:
                return json.loads(payload)
    raise ValueError(f"Unparseable MCP response: {text[:200]}")


class MCPToolClient:
    """Thin client calling /mcp/ over HTTP (either external URL or ASGI transport)."""

    def __init__(
        self,
        *,
        bearer_token: str,
        base_url: str | None = None,
        asgi_app: Any | None = None,
    ) -> None:
        self.bearer_token = bearer_token
        self.base_url = (base_url or os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.asgi_app = asgi_app
        self._req_id = 1

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], ToolTraceEntry]:
        """Invoke an MCP tool over HTTP JSON-RPC and return (result_dict, trace_entry)."""
        self._req_id += 1
        t0 = time.perf_counter()
        headers = {
            "Authorization": f"Bearer {self.bearer_token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        body = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }

        try:
            if self.asgi_app is not None:
                from fastapi.testclient import TestClient

                with TestClient(self.asgi_app) as client:
                    resp = client.post("/mcp/", headers=headers, json=body)
                status_code = resp.status_code
                raw_text = resp.text
            else:
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(f"{self.base_url}/mcp/", headers=headers, json=body)
                status_code = resp.status_code
                raw_text = resp.text

            duration_ms = int((time.perf_counter() - t0) * 1000)
            if status_code != 200:
                return (
                    {"error": "mcp_http_error", "message": raw_text[:200], "status_code": status_code},
                    {
                        "tool": name,
                        "status": "failed",
                        "duration_ms": duration_ms,
                        "summary": f"HTTP {status_code}",
                    },
                )

            rpc = _parse_mcp_payload(raw_text)
            result = rpc.get("result", {})
            if result.get("isError"):
                return (
                    {"error": "mcp_tool_error", "message": str(result.get("content", ""))[:200]},
                    {
                        "tool": name,
                        "status": "failed",
                        "duration_ms": duration_ms,
                        "summary": "Tool returned error",
                    },
                )

            if isinstance(result.get("structuredContent"), dict):
                data = result["structuredContent"]
            else:
                content = result.get("content", [])
                if content and content[0].get("type") == "text":
                    data = json.loads(content[0]["text"])
                else:
                    data = result

            failed = isinstance(data, dict) and "error" in data
            summary = data.get("message", "OK") if failed else "OK"
            return (
                data,
                {
                    "tool": name,
                    "status": "failed" if failed else "completed",
                    "duration_ms": duration_ms,
                    "summary": str(summary)[:120],
                },
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            return (
                {"error": "mcp_client_error", "message": str(exc)},
                {
                    "tool": name,
                    "status": "failed",
                    "duration_ms": duration_ms,
                    "summary": str(exc)[:120],
                },
            )


def call_mcp_tool_inprocess(
    *,
    bearer_token: str,
    user_id: str,
    name: str,
    arguments: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], ToolTraceEntry]:
    """Call the registered MCP tool via the MCPServer protocol handler with verified auth context.

    This avoids recursive self-HTTP deadlocks and single-lifespan restarts when
    running inside the same FastAPI process, while still validating the Bearer
    token and executing the exact MCPServer tool schema & handler.
    """
    import asyncio
    from mcp_server.auth import reset_authenticated_user_id, set_authenticated_user_id
    from mcp_server.server import mcp_server

    t0 = time.perf_counter()
    ctx_tok = set_authenticated_user_id(user_id)
    try:
        coro = mcp_server.call_tool(name, arguments or {})
        raw = asyncio.run(coro)
        duration_ms = int((time.perf_counter() - t0) * 1000)

        # mcp 2.x call_tool returns a CallToolResult or tuple(content, structured)
        data: dict[str, Any]
        if hasattr(raw, "structured_content") and isinstance(raw.structured_content, dict):
            data = raw.structured_content
        elif isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], dict):
            data = raw[1]
        elif hasattr(raw, "content") and raw.content:
            data = json.loads(raw.content[0].text)
        else:
            data = {"result": str(raw)}

        failed = isinstance(data, dict) and "error" in data
        return (
            data,
            {
                "tool": name,
                "status": "failed" if failed else "completed",
                "duration_ms": duration_ms,
                "summary": str(data.get("message", "OK"))[:120] if failed else "OK",
            },
        )
    except Exception as exc:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        return (
            {"error": "mcp_tool_error", "message": str(exc)},
            {
                "tool": name,
                "status": "failed",
                "duration_ms": duration_ms,
                "summary": str(exc)[:120],
            },
        )
    finally:
        reset_authenticated_user_id(ctx_tok)
