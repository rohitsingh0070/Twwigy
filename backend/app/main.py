"""Twiggy Genie FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, cart, chat, eval as eval_router, orders, restaurants, tokens, users, voice
from app.security.config import get_frontend_origin
from mcp_server.server import mcp_asgi_app, mcp_server


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp_server.session_manager.run():
        yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Twiggy Genie API",
        version="0.6.0",
        description="AI-powered food ordering commerce backend with guardrails and remote MCP server.",
        lifespan=lifespan,
    )

    raw_origins = get_frontend_origin()
    allowed_origins = [
        o.strip().rstrip("/")
        for o in raw_origins.split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=r"^https://[a-zA-Z0-9-]+\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(eval_router.router)
    app.include_router(auth.router)
    app.include_router(tokens.router)
    app.include_router(users.router)
    app.include_router(restaurants.router)
    app.include_router(cart.router)
    app.include_router(orders.router)
    app.include_router(chat.router)
    app.include_router(voice.router)

    # Mount Streamable HTTP MCP server at /mcp (protected by Bearer token auth)
    app.mount("/mcp", mcp_asgi_app)

    @app.get("/", tags=["health"])
    def root() -> dict[str, str]:
        return {
            "service": "Twiggy Genie API",
            "status": "ok",
            "docs": "/docs",
            "health": "/health",
            "mcp": "/mcp/",
            "frontend": get_frontend_origin(),
        }

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
