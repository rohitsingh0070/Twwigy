# Twiggy Genie

AI-powered food ordering platform built with **FastAPI**, **Neon PostgreSQL**, **LangGraph + Gemini**, the **Official Python MCP SDK**, and **React + Vite + TypeScript** (CSS Modules / Vanilla CSS).

## Project Status

- **Phase 1 — Repository, environment & dataset inspection:** Complete. See [docs/DATASET_INVENTORY.md](docs/DATASET_INVENTORY.md).
- **Phase 2 — Neon PostgreSQL & data ingestion:** Complete (`13/13` tables migrated, `120` restaurants & `3,000` dishes seeded idempotently).
- **Phase 3 — Authentication, profiles & eval token:** Complete (`POST /api/eval/token`, Google OAuth verification, `GET /api/users/me`, `PUT /api/users/profile`; `9/9` pytest tests passed on Neon).
- **Phase 4 — Restaurant, menu & ETA commerce services:** Complete (shared diet/Jain/allergen guardrails, distance-based ETA, `GET /api/restaurants` & `/menu`; `9/9` pytest tests passed on Neon).
- **Phase 5 — Cart, preview, confirmation & order lifecycle:** Complete (single active cart, server-side pricing, hashed 5-min cart-bound confirmations, `>₹2,000` double approval, idempotent checkout, simulator & SSE; `4/4` test suites passed on Neon).
- **Phase 6 — Remote MCP server (`/mcp`):** Complete (`mcp 2.4.1` Streamable HTTP, Bearer auth middleware, all 8 required tools backed by shared services; smoke test passed).
- **Phase 7 — MCP client integration & contract testing:** Complete (documented in [docs/MCP_TOOLS.md](docs/MCP_TOOLS.md); `3/3` HTTP JSON-RPC contract & authorization suites passed on Neon).
- **Phase 8 — Genie LangGraph + Gemini agent:** Complete (multi-turn `StateGraph`, MCP-only tool routing, clarifying questions, approval gate, `/api/chat` with Neon persistence; `2/2` test suites passed).
- **Phase 9 — Guardrails & adversarial safety:** Complete (allergen/Jain/diet fail-closed, budget trap, 8 prompt-injection restaurants neutralized, `>₹2,000` double approval, stale-price cart hash mismatch, forged confirmation bypass rejected; `6/6` passed on Neon).
- **Phase 10 — React Genie dashboard (Vanilla CSS, no Tailwind):** Complete (3-column responsive UI, Genie chat + live MCP tool trace, Explore Restaurants/Menu, live Cart + explicit approval & `>₹2,000` double confirmation, Order Tracker, Profile; `tsc -b && vite build` passed in 598ms).
- **Phase 11 — Evaluation & failure analysis:** Complete (`30/30` intents passed, `100.0%` success rate, `0` constraint violations, `0.97` avg tool calls, `9.39s` avg latency, `$0.00` deterministic mode). See [evals/failure_analysis.md](evals/failure_analysis.md).

## Repository Structure

```text
Twwigy/
├── frontend/          # React + Vite + TypeScript + CSS Modules / Vanilla CSS
├── backend/
│   ├── app/           # FastAPI REST API, models, schemas, services, guardrails, simulator
│   ├── mcp_server/    # Streamable HTTP MCP server (/mcp) & 8 required tools
│   ├── agent/         # LangGraph + Gemini agent workflow
│   ├── migrations/    # Alembic migrations
│   └── tests/         # Automated test suite
├── dataset/
│   ├── raw/           # Original unmodified dataset files
│   └── processed/     # Normalized seed-ready outputs (Phase 2)
├── scripts/           # Dataset inspection, normalization & seeding scripts
├── evals/             # Evaluation harness & failure analysis (Phase 11)
└── docs/              # Data dictionary, schema, MCP & API documentation
```

## Quick Setup (Phase 1)

1. Copy `.env.example` to `.env` and fill in local credentials when ready.
2. Inspect the dataset with:
   ```powershell
   python scripts/inspect_dataset.py
   ```
3. See [docs/DATASET_INVENTORY.md](docs/DATASET_INVENTORY.md) for the complete dataset inventory and data dictionary.
