# Lemon Squeezy API — List all orders (trimmed excerpt)

Sources (retrieved 2026-12-06):
- https://docs.lemonsqueezy.com/api/getting-started/requests
- https://docs.lemonsqueezy.com/api/orders/list-all-orders

Base URL: `https://api.lemonsqueezy.com`

## Requests

The Lemon Squeezy API is a JSON:API compliant REST API. Requests must send these headers:

```
Accept: application/vnd.api+json
Content-Type: application/vnd.api+json
Authorization: Bearer {api_key}
```

## Authentication

The Lemon Squeezy API uses API keys to authenticate requests. API keys can be created in both
live and test modes; use a test mode key in development and testing environments.

```
curl "https://api.lemonsqueezy.com/v1/users/me" \
  -H 'Accept: application/vnd.api+json' \
  -H 'Content-Type: application/vnd.api+json' \
  -H 'Authorization: Bearer {api_key}'
```

## Pagination

The Lemon Squeezy API uses page-based pagination for all "list" endpoints. The responses contain
JSON:API pagination objects, including a top-level `links` object with (URL-encoded) `first`,
`last`, `next` and `prev` links:

```json
{
  "links": {
    "first": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=1&page%5Bsize%5D=10&sort=-createdAt",
    "last": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=5&page%5Bsize%5D=10&sort=-createdAt",
    "next": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=4&page%5Bsize%5D=10&sort=-createdAt",
    "prev": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=2&page%5Bsize%5D=10&sort=-createdAt"
  }
}
```

You can use `links.next` to continue through the pages of your query. If `next` is not in the
`links` object, you have reached the last page. The response also contains a pagination object in
`meta.page`:

```json
{ "meta": { "page": { "currentPage": 3, "from": 21, "lastPage": 5, "perPage": 10, "to": 30, "total": 47 } } }
```

To make custom paginated queries, use the `page[size]` parameter to determine how many results to
return per page (default is 10, minimum is 1 and maximum is 100) and `page[number]` to determine
which page to retrieve:

```
GET /v1/orders?page[number]=3&page[size]=100
```

## List all orders

`GET /v1/orders`

Returns a paginated list of orders, ordered by `created_at` descending.

### Filter parameters

| Name | Description |
|------|-------------|
| `filter[store_id]` | Return only orders belonging to the store with this ID. |
| `filter[user_email]` | Return only orders where the `user_email` field equals this email address. |
| `filter[order_number]` | Return only the order with this order number. |

### Response

```json
{
  "meta": { "page": { "currentPage": 1, "from": 1, "lastPage": 1, "perPage": 10, "to": 10, "total": 10 } },
  "jsonapi": { "version": "1.0" },
  "links": {
    "first": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=1&page%5Bsize%5D=10&sort=-createdAt",
    "last": "https://api.lemonsqueezy.com/v1/orders?page%5Bnumber%5D=1&page%5Bsize%5D=10&sort=-createdAt"
  },
  "data": [
    {
      "type": "orders",
      "id": "1",
      "attributes": {
        "store_id": 1,
        "customer_id": 1,
        "identifier": "104e18a2-d755-4d4b-80c4-a6c1dcbe1c10",
        "order_number": 1,
        "user_name": "John Doe",
        "user_email": "johndoe@example.com",
        "currency": "USD",
        "subtotal": 999,
        "tax": 200,
        "total": 1199,
        "status": "paid",
        "total_formatted": "$11.99",
        "created_at": "2021-08-17T09:45:53.000000Z",
        "updated_at": "2021-08-17T09:45:53.000000Z",
        "test_mode": false
      },
      "relationships": { "store": { "links": { "related": "https://api.lemonsqueezy.com/v1/orders/1/store" } } },
      "links": { "self": "https://api.lemonsqueezy.com/v1/orders/1" }
    }
  ]
}
```

Money amounts such as `subtotal`, `tax` and `total` are positive integers in cents.
