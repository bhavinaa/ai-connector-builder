# Pipelinr CRM API v3

Base URL: `http://127.0.0.1:8765`

## Authentication

Use your private access token as a bearer token on every request:

```
Authorization: Bearer <your_access_token>
```

A missing or invalid token returns `401` with `{"error": "unauthorized"}`.

## List accounts

`GET /crm/v3/objects/accounts`

Returns the company accounts in your CRM.

### Query parameters

| Name | Type | Description |
|------|------|-------------|
| `count` | integer | Maximum accounts per page, 1–100. Default 10. |
| `resume` | string | Opaque paging token from a previous response. Omit for the first page. |

### Pagination

Responses include a `continuation` object while more results exist. Read the token at
`continuation.next.resume` and send it back unchanged as the `resume` query parameter to get the
next page. Tokens are opaque: do not try to build or modify them. On the last page the
`continuation` object is **not present** in the response.

### Response

```json
{
  "items": [
    {
      "uid": "acc-3f9a1c0b7e",
      "props": {
        "org_name": "Cedar Labs",
        "seat_count": 42,
        "tier": "growth"
      },
      "created_iso": "2024-01-06T10:15:00Z"
    }
  ],
  "continuation": {
    "next": { "resume": "Y3JtOjU" }
  }
}
```

### Account object

| Field | Type | Description |
|-------|------|-------------|
| `uid` | string | Unique account identifier. |
| `props` | object | Account properties (below). |
| `props.org_name` | string | Organisation name. |
| `props.seat_count` | integer | Number of licensed seats. |
| `props.tier` | string | One of `free`, `starter`, `growth`, `enterprise`. |
| `created_iso` | string | Creation time, ISO 8601 in UTC. |
