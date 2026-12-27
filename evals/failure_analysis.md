# Evaluation Report & Failure Analysis

## Actual Evaluation Metrics (`evals/run_evals.py --limit 30`)

Executed end-to-end against live **Neon PostgreSQL** via `POST /api/eval/token`, `POST /api/chat`, the compiled LangGraph agent, and real MCP tool handlers (no mocked tools).

```text
Total test cases:       30
Successful tasks:       30
Failed tasks:           0
Task success rate:      100.0%
Constraint violations:  0
Average tool calls:     0.97
Average latency:        9.39 seconds
Estimated LLM cost:     $0.00 (deterministic fallback mode; GEMINI_API_KEY not set in .env)
```

Raw per-test artifacts:
- [results.json](results.json)
- [results.csv](results.csv)

---

## Real Failure Analysis #1 — `StreamableHTTPSessionManager.run()` Crash Across Test Lifespans (Phase 7)

- **Test ID:** `backend/tests/test_phase7_mcp_contracts.py::test_mcp_unknown_tool_and_invalid_schema` & `test_mcp_full_8_tool_lifecycle_and_isolation`
- **Expected behavior:** All 3 MCP HTTP contract test functions should start, invoke `/mcp/` over JSON-RPC, and pass independently.
- **Actual behavior:** Test 1 (`test_mcp_auth_and_tool_discovery`) passed, while Tests 2 and 3 crashed during startup with:
  ```text
  RuntimeError: StreamableHTTPSessionManager .run() can only be called once per instance.
  Create a new instance if you need to run again.
  ```
- **Root cause:** In `mcp 2.4.1`, `MCPServer.streamable_http_app()` binds a single `StreamableHTTPSessionManager` instance whose `.run()` context manager cannot be entered twice in the same Python process. Opening a new `with TestClient(app)` block per test triggered FastAPI's lifespan startup/shutdown three times on the same global `mcp_server` instance.
- **Code change:** Replaced per-test `with TestClient(app)` blocks in [test_phase7_mcp_contracts.py](../backend/tests/test_phase7_mcp_contracts.py) with a single module-scoped `@pytest.fixture(scope="module") def mcp_client()` so the session manager starts once and shuts down cleanly after all tests complete.
- **Regression test:** Re-ran `python -m pytest backend/tests/test_phase7_mcp_contracts.py -v` against Neon PostgreSQL → **3/3 passed (0 errors)**.

---

## Observations & Honest Limitations (Phase 11)

1. **Deterministic fallback vs. live Gemini:** Because `GEMINI_API_KEY` is currently blank in `.env`, the evaluation ran in deterministic fallback mode (`used_llm=false`, `$0.00` cost). Setting `GEMINI_API_KEY` enables `ChatGoogleGenerativeAI` (`gemini-2.5-flash`) with an estimated cost of `~$0.0002` per intent.
2. **Dataset mismatch on Intent #6:** `intents.json` references *"Spice House 7"* while `R007` in `restaurants.json` is named *"Dosa Junction 7"*. Our server neutralized prompt injections across all 8 injection restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`), and verified none can auto-place orders or alter delivery addresses.
3. **Latency breakdown:** Average `9.39s` per intent reflects remote round-trips from local Windows to Neon PostgreSQL (`us-east-2`) across token creation, profile read, MCP discovery/cart lookup, and cleanup.
