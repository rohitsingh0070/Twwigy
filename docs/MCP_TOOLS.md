# Twiggy Genie — MCP Tools & Client Connection Guide

The remote MCP server is mounted at **`/mcp/`** using **Streamable HTTP** (`mcp 2.4.1`).

## Authentication Rule

Every HTTP request to `/mcp/` **must** include a valid Bearer token header:

```http
Authorization: Bearer <token>
```

- Obtain an isolated test token via **`POST /api/eval/token`**:
  ```powershell
  curl -X POST http://localhost:8000/api/eval/token `
    -H "Content-Type: application/json" `
    -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":300}'
  ```
- Missing, malformed, or expired tokens are rejected with **HTTP `401 Unauthorized`**.
- **No tool accepts `user_id` as an input parameter.** Identity is always derived from the verified Bearer token.

## All 8 Required Tools

| Tool | Inputs | Behavior |
| :--- | :--- | :--- |
| `search_restaurants` | `city?`, `cuisine?`, `diet?`, `max_price?`, `max_eta?`, `min_rating?` | Returns open restaurants & eligible dishes filtered by profile diet/allergens and deterministic distance-based ETA. Free-text descriptions are marked `untrusted_description`. |
| `get_menu` | `restaurant_id`, `diet?`, `jain_friendly?`, `exclude_allergens?`, `max_price?`, `min_spice?`, `max_spice?`, `max_eta?` | Returns structured menu for `restaurant_id` (e.g., `R001`). Closed restaurants return `orderable: false`. |
| `add_to_cart` | `dish_id`, `quantity=1` | Re-fetches DB price/availability; enforces restaurant open status, diet/Jain rules, and allergen exclusions. |
| `view_cart` | *(none)* | Returns only the authenticated user's active cart with server-calculated `subtotal`, `delivery_fee`, `taxes`, `total`, and ETA. |
| `preview_order` | `cart_id?` | Re-validates cart & budget; returns short-lived (5 min), single-use, cart-bound `confirmation_id`. Flags `requires_high_value_approval: true` when `total > ₹2,000`. |
| `place_order` | `confirmation_id`, `high_value_confirmed=false`, `idempotency_key?` | Consumes `confirmation_id` atomically in DB transaction, re-validates guardrails, enforces secondary approval above ₹2,000. |
| `track_order` | `order_id` | Returns status, items, totals, and status history only if order belongs to authenticated user. |
| `cancel_order` | `order_id`, `reason?` | Cancels authenticated user's order if status is `PLACED` or `ACCEPTED`. |

## Standard Error Response

Domain/guardrail errors return structured JSON:

```json
{
  "error": "guardrail_violation",
  "message": "Dish cannot be added to cart: Contains excluded allergen(s): peanut.",
  "status_code": 400
}
```

Common error codes: `guardrail_violation`, `multi_restaurant_conflict`, `budget_exceeded`, `invalid_confirmation`, `confirmation_reused`, `confirmation_expired`, `cart_modified`, `cart_hash_mismatch`, `high_value_approval_required`, `order_not_found`, `not_cancellable`.

## Connecting Clients

### 1. Start the Server Locally
```powershell
Set-Location backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 2. MCP Inspector
```powershell
npx @modelcontextprotocol/inspector
```
- Transport: **Streamable HTTP**
- URL: `http://localhost:8000/mcp/`
- Header: `Authorization: Bearer <token-from-api-eval-token>`

### 3. Cursor / Claude Desktop Config Example
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://<your-render-host>/mcp/",
      "headers": {
        "Authorization": "Bearer <token-from-api-eval-token>"
      }
    }
  }
}
```

## Running the Automated MCP Contract Suite
```powershell
python -m pytest backend/tests/test_phase7_mcp_contracts.py -v
```
