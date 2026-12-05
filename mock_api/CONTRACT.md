# Mock API contract

One FastAPI app (`mock_api/app.py`) serves all 5 mock targets on `http://127.0.0.1:8765`
(`MOCK_API_PORT` overrides the port). Data is synthetic, seeded and deterministic: the same
records in the same order on every start. Field names are deliberately unlike the real APIs
they imitate, so a model can't answer from memory (H4).

All mocks require auth; a wrong or missing key returns `401 {"error": "unauthorized"}`.
The harness always passes the key as user config `{"api_key": "test-key"}`, so manifests
reference it as `{{ config['api_key'] }}`.

Every target's ground-truth query uses `page_size: 5` and spans at least 3 pages (DD-18).
Record counts are deliberately **not** multiples of 5 except where noted, so the last page is short.

| Target | Imitates | Path | Auth | Pagination | Records |
|--------|----------|------|------|------------|---------|
| `mock_billing` | Stripe | `GET /billing/v1/patrons` | `Authorization: Bearer <key>` | Cursor from last record: `max_items=N`, `after_token=<patron_ref of last record>`; body `{"entries": [...], "more_available": bool}` | 23 |
| `mock_crm` | HubSpot | `GET /crm/v3/objects/accounts` | `Authorization: Bearer <key>` | Opaque cursor: `count=N`, `resume=<token>`; body `{"items": [...], "continuation": {"next": {"resume": "<token>"}}}`; `continuation` absent on last page | 17 |
| `mock_orders` | Shopify | `GET /shop/api/purchases.json` | `X-Shop-Token: <key>` | Link header: `per=N`, then follow `Link: <url>; rel="next"` (absent on last page); body `{"purchases": [...]}` | 26 |
| `mock_tickets` | Zendesk | `GET /helpdesk/api/cases` | `X-Helpdesk-Key: <key>` | Offset: `take=N`, `skip=M`; body `{"cases": [...], "total_cases": 31}`; last page is short | 31 |
| `mock_internal` | An internal company API | `GET /internal/v2/reports/shipments` | `X-Internal-Auth: <key>` | Continuation token: `batch=N`, `token=<t>`; body `{"result": {"payload": {"rows": [...]}}, "meta": {"continuation_token": "<t>" or null}}` | 20 (exact multiple of 5: the last full page is followed by an empty page with a null token) |

## Record shapes

| Target | ID field | Fields (type) | Value traps |
|--------|----------|---------------|-------------|
| `mock_billing` | `patron_ref` (string, `pat_0001`…) | `patron_ref`, `amount_minor` (integer, cents), `signup_epoch` (integer, unix seconds), `standing` (string) | Amount is in minor units |
| `mock_crm` | `uid` (string) | `uid`, `props` (object: `org_name` string, `seat_count` integer, `tier` string), `created_iso` (string, ISO 8601) | Useful fields are nested under `props` |
| `mock_orders` | `purchase_no` (integer) | `purchase_no`, `total_str` (string, e.g. `"19.99"`), `buyer_email` (string), `placed` (string, ISO 8601) | Money is a string |
| `mock_tickets` | `case_key` (string) | `case_key`, `headline` (string), `urgency` (integer 1–4), `opened_at` (string, ISO 8601) | Response has a `total_cases` field |
| `mock_internal` | `shipment_uuid` (string) | `shipment_uuid`, `weight_g` (integer, grams), `dest_code` (string), `shipped_ts` (integer, unix ms) | Deeply nested record path; unix **milliseconds** |

## Test hooks

- `GET /health` returns `{"ok": true}`; no auth.
- Docs for each mock are hand-written markdown in `apis/docs/<target>.md` (like real HTML docs),
  not FastAPI's auto-generated spec.
