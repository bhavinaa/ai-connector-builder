# Logistics Reporting Service — internal API v2

Internal service owned by the Logistics Platform team. Base URL: `http://127.0.0.1:8765`

## Auth

Pass your service key in the `X-Internal-Auth` header. Bearer tokens are **not** accepted.

```
X-Internal-Auth: <service_key>
```

Bad or missing keys get `401 {"error": "unauthorized"}`.

## Shipments report

`GET /internal/v2/reports/shipments`

Streams the shipments report in batches.

| Param | Type | Notes |
|-------|------|-------|
| `batch` | int | Rows per batch, 1–100 (default 10). |
| `token` | string | Continuation token from the previous batch. Leave out for the first batch. |

### Paging

Each response carries `meta.continuation_token`. If it is a string, pass it as `token` to get the
next batch. If it is `null`, the report is finished. Note: when the last batch happens to be
full, the service only finds out there is nothing left on the following call, so you may receive
one final batch with **zero rows** and a `null` token. Keep reading until the token is `null`.

### Response

Rows are wrapped in a standard service envelope:

```json
{
  "result": {
    "payload": {
      "rows": [
        {
          "shipment_uuid": "9b2e4c1a-7f3d-4e8a-b0c5-1d2e3f4a5b6c",
          "weight_g": 1250,
          "dest_code": "SIN",
          "shipped_ts": 1704153600000
        }
      ]
    }
  },
  "meta": { "continuation_token": "aW50OjU" }
}
```

### Row fields

| Field | Type | Notes |
|-------|------|-------|
| `shipment_uuid` | string | Unique shipment ID (UUID). |
| `weight_g` | int | Weight in grams. |
| `dest_code` | string | Destination airport code, e.g. `SIN`. |
| `shipped_ts` | int | Ship time as Unix epoch **milliseconds**. |
