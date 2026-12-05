# Billing API: Patrons

Base URL: `__BASE_URL__`

## Authentication

Send your secret key as a bearer token: `Authorization: Bearer <key>`.

## List patrons

`GET /billing/v1/patrons`

Query parameters:

| Name | Description |
|------|-------------|
| `max_items` | Page size (1-100, default 10) |
| `after_token` | Return patrons after this `patron_ref` (the last one on the previous page) |

Response:

```json
{"entries": [{"patron_ref": "pat_0001", "amount_minor": 1001, "signup_epoch": 1700000001,
  "standing": "active"}], "more_available": true}
```

When `more_available` is `false` you have reached the last page.
