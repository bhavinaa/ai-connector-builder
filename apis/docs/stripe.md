# Stripe API — List all customers (trimmed excerpt)

Sources (retrieved 2026-12-06):
- https://docs.stripe.com/api/authentication
- https://docs.stripe.com/api/pagination
- https://docs.stripe.com/api/customers/list

Base URL: `https://api.stripe.com`

## Authentication

The Stripe API uses API keys to authenticate requests. Sandbox (test mode) secret keys start
with `sk_test_`. The Stripe API authenticates requests using HTTP Basic Auth. Provide your API key
as the basic auth username value. You don't need to provide a password. If you need to
authenticate using bearer auth (for example, for a cross-origin request), use
`-H "Authorization: Bearer sk_test_..."` instead of `-u sk_test_...`.

Make all API requests over HTTPS. Calls made over plain HTTP fail. API requests without
authentication also fail.

## Pagination

All top-level API resources have support for bulk fetches through "list" API methods. These list
API methods share a common structure and accept, at a minimum, the following three parameters:
`limit`, `starting_after`, and `ending_before`.

Stripe's list API methods use cursor-based pagination through the `starting_after` and
`ending_before` parameters. Both parameters accept an existing object ID value and return objects
in reverse chronological order. `starting_after` and `ending_before` are mutually exclusive.

| Parameter | Description |
|-----------|-------------|
| `limit` (optional, default 10) | A limit on the number of objects to return, between 1 and 100. |
| `starting_after` (optional, object ID) | A cursor for pagination. `starting_after` is an object ID that defines your place in the list. For example, if you make a list request and receive 100 objects, ending with `obj_foo`, your subsequent call can include `starting_after=obj_foo` to fetch the next page of the list. |
| `ending_before` (optional, object ID) | A cursor for pagination; fetches the previous page. |

### List response format

| Field | Description |
|-------|-------------|
| `object` | string, value is `"list"`. |
| `data` | array: an array containing the actual response elements, paginated by any request parameters. |
| `has_more` | boolean: whether or not there are more elements available after this set. If `false`, this set comprises the end of the list. |
| `url` | string: the URL for accessing this list. |

## List all customers

`GET /v1/customers`

Returns a list of your customers. The customers are returned sorted by creation date, with the
most recent customers appearing first.

### Parameters

| Name | Type | Description |
|------|------|-------------|
| `email` | string | A case-sensitive filter on the list based on the customer's `email` field. |
| `created` | object or integer | Only return customers that were created during the given date interval. Use `created[gt]`, `created[gte]`, `created[lt]`, `created[lte]` with a Unix timestamp (seconds). |
| `limit` | integer | See Pagination. |
| `starting_after` | string | See Pagination. |
| `ending_before` | string | See Pagination. |

### Returns

A dictionary with a `data` property that contains an array of up to `limit` customers, starting
after customer `starting_after`. Each entry in the array is a separate customer object. If no more
customers are available, the resulting array will be empty.

```
curl -G https://api.stripe.com/v1/customers \
  -u "sk_test_...:" \
  -d limit=3
```

```json
{
  "object": "list",
  "url": "/v1/customers",
  "has_more": false,
  "data": [
    {
      "id": "cus_NffrFeUfNV2Hib",
      "object": "customer",
      "address": null,
      "balance": 0,
      "created": 1680893993,
      "currency": null,
      "delinquent": false,
      "description": null,
      "email": "jennyrosen@example.com",
      "livemode": false,
      "metadata": {},
      "name": "Jenny Rosen",
      "phone": null
    }
  ]
}
```

### Customer object (selected fields)

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique identifier for the object. |
| `created` | integer | Time at which the object was created. Measured in seconds since the Unix epoch. |
| `email` | nullable string | The customer's email address. |
| `name` | nullable string | The customer's full name or business name. |
| `balance` | integer | Current balance in the smallest currency unit (e.g. cents). |
