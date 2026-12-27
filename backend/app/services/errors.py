"""Shared domain exceptions for commerce services."""

from __future__ import annotations


class CommerceError(Exception):
    """Base error with HTTP status mapping for REST and structured errors for MCP."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "commerce_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
