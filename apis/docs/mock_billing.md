# Ledgerly Billing API v1

Base URL: `http://127.0.0.1:8765`

## Authentication

Every request must send your secret key as a bearer token:

```
Authorization: Bearer <your_api_key>
```

Requests without a valid key get `401 Unauthorized` with body `{"error": "unauthorized"}`.

## List patrons

`GET /billing/v1/patrons`

Returns the patrons (paying customers) on your account, oldest first.

### Query parameters

| Name | Type | Description |
|------|------|-------------|
| `max_items` | integer | How many patrons to return per page, 1–100. Default 10. |
| `after_token` | string | A `patron_ref`. Returns patrons that come after this one. Omit for the first page. |

### Pagination

Lists are paginated with a cursor. To get the next page, pass the `patron_ref` of the **last
patron on the current page** as `after_token`. The response field `more_available` is `true`
while further pages exist and `false` on the final page.

### Response

```json
{
  "entries": [
    {
      "patron_ref": "pat_0001",
      "amount_minor": 4599,
      "signup_epoch": 1704402572,
      "standing": "active"
    }
  ],
  "more_available": true
}
```

### Patron object

| Field | Type | Description |
|-------|------|-------------|
| `patron_ref` | string | Unique identifier, e.g. `pat_0001`. |
| `amount_minor` | integer | Current plan amount in the smallest currency unit (cents). `4599` means 45.99. |
| `signup_epoch` | integer | Sign-up time as a Unix timestamp in seconds. |
| `standing` | string | One of `active`, `past_due`, `canceled`, `trialing`. |

### Example

```
curl -H "Authorization: Bearer $KEY" \
  "http://127.0.0.1:8765/billing/v1/patrons?max_items=2&after_token=pat_0002"
```
