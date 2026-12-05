# Storefront Admin API — Purchases

Base URL: `http://127.0.0.1:8765`

## Authentication

Send your Admin API token in a custom header on every request:

```
X-Shop-Token: <your_admin_token>
```

Requests with a missing or wrong token return `401` and `{"error": "unauthorized"}`.

## List purchases

`GET /shop/api/purchases.json`

Returns completed purchases (orders) in the store, oldest first.

### Query parameters

| Name | Type | Description |
|------|------|-------------|
| `per` | integer | Purchases per page, 1–100. Default 10. |

### Pagination

This endpoint uses link-based pagination. When more results exist, the response includes an
HTTP `Link` header with the URL of the next page:

```
Link: <http://127.0.0.1:8765/shop/api/purchases.json?per=5&page_info=c2hvcDo1>; rel="next"
```

Request that URL as-is to get the next page; it already carries every parameter you need.
When there is no `rel="next"` link (no `Link` header at all), you are on the last page.

### Response

```json
{
  "purchases": [
    {
      "purchase_no": 1001,
      "total_str": "159.39",
      "buyer_email": "delta12@example.com",
      "placed": "2024-01-03T01:04:00Z"
    }
  ]
}
```

### Purchase object

| Field | Type | Description |
|-------|------|-------------|
| `purchase_no` | integer | Unique purchase number. |
| `total_str` | string | Order total in the store currency, as a decimal string (e.g. `"19.99"`). |
| `buyer_email` | string | Buyer's email address. |
| `placed` | string | When the purchase was placed, ISO 8601 in UTC. |
