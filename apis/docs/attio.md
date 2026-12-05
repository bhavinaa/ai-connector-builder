# Attio REST API — List person records (trimmed excerpt)

Sources (retrieved 2026-12-06):
- https://docs.attio.com/rest-api/guides/authentication
- https://docs.attio.com/rest-api/guides/pagination
- https://docs.attio.com/rest-api/endpoint-reference/records/list-records

Base URL: `https://api.attio.com`

## Authentication

Requests are authenticated with an access token sent as a bearer token:

```
Authorization: Bearer <access_token>
```

HTTP Basic Authentication is also supported (the token as the username, password left blank), but
Bearer authentication is recommended. This endpoint needs the scopes `record_permission:read` and
`object_configuration:read`.

## List records

`POST /v2/objects/{object}/records/query`

Lists people, company or other records, with the option to filter and sort results. Use
`people` as `{object}` for person records. Parameters are sent in the JSON request body.

### Body parameters

| Name | Type | Description |
|------|------|-------------|
| `filter` | object | An object used to filter results to a subset of results. |
| `sorts` | object[] | Sort order, e.g. `[{"direction": "asc", "attribute": "name", "field": "last_name"}]`. |
| `limit` | number | The maximum number of results to return. Defaults to 500. |
| `offset` | number | The number of results to skip over before returning. Defaults to 0. |

```
curl --request POST \
  --url https://api.attio.com/v2/objects/people/records/query \
  --header 'Authorization: Bearer <token>' \
  --header 'Content-Type: application/json' \
  --data '{"limit": 500, "offset": 0}'
```

### Response (200)

```json
{
  "data": [
    {
      "id": {
        "workspace_id": "14beef7a-99f7-4534-a87e-70b564330a4c",
        "object_id": "97052eb9-e65e-443f-a297-f2d9a4a7f795",
        "record_id": "bf071e1f-6035-429d-b874-d83ea64ea13b"
      },
      "created_at": "2022-11-21T13:22:49.061281000Z",
      "web_url": "https://app.attio.com/salarya/person/bf071e1f-6035-429d-b874-d83ea64ea13b",
      "values": {}
    }
  ]
}
```

`id.record_id` uniquely identifies a record.

## Pagination (limit/offset)

When using limit/offset pagination, two parameters are used: `limit` controls the maximum number
of results that an endpoint can return, and `offset` controls how many values to skip over in the
result set (default 0).

When querying all results, your initial call should pass an `offset` of 0. If the number of
results you receive is less than the value of the `limit` parameter, you have reached the end of
the result set and can end pagination. Otherwise, make another API call with a new `offset` set to
the previous offset + limit, and repeat until you are at the end of the list.

For a POST endpoint using a body, your requests would look like this:

```
POST /v2/objects/people/records/query
{ "limit": 50, "offset": 50 }
```
