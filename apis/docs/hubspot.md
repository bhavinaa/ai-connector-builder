# HubSpot CRM API — Contacts (trimmed excerpt)

Sources (retrieved 2026-12-06):
- https://developers.hubspot.com/docs/guides/apps/private-apps/overview
- https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/basic/get-crm-v3-objects-contacts

Base URL: `https://api.hubapi.com`

## Authentication (private app access token)

To make API calls with a private app, set the `Authorization` header to `Bearer [YOUR_TOKEN]`:

```
GET https://api.hubapi.com/crm/v3/objects/contacts
Authorization: Bearer YOUR_TOKEN
Content-Type: application/json
```

Required scope for reading contacts: `crm.objects.contacts.read`.

## Retrieve contacts

`GET /crm/v3/objects/contacts`

Retrieve a page of contacts. By default, the endpoint returns 10 records per page and the
following properties: `createdate`, `email`, `firstname`, `hs_object_id`, `lastmodifieddate`,
`lastname`. To return specific properties, include the `properties` parameter with a
comma-separated list of property names.

### Query parameters

| Name | Type | Description |
|------|------|-------------|
| `limit` | integer | The maximum number of results to display per page. Default 10. |
| `after` | string | The paging cursor token of the last successfully read resource will be returned as the `paging.next.after` JSON property of a paged response containing more results. |
| `properties` | string (comma-separated) | Properties to be returned in the response. |
| `archived` | boolean | Whether to return only results that have been archived. Default false. |

### Pagination

To retrieve more contacts than the `limit`, include the `after` parameter with the `after` value
returned from the previous request. In your response, under the `paging` object below the list of
returned contacts, the `after` value identifies the next contact that would have been returned. To
request more contacts starting with the next value, make a GET request to
`/crm/v3/objects/contacts?limit=50&after={after}`.

> Editor's note (not on the source page): on the last page the response has no `paging.next`
> object; that is how a client knows to stop.

### Response

```json
{
  "results": [
    {
      "id": "33451",
      "properties": {
        "createdate": "2022-06-01T14:31:48.469Z",
        "email": "lorelai@thedragonfly.com",
        "firstname": "Lorelai",
        "hs_object_id": "33451",
        "lastmodifieddate": "2025-07-07T20:27:17.947Z",
        "lastname": "Gilmore"
      },
      "createdAt": "2022-06-01T14:31:48.469Z",
      "updatedAt": "2025-07-07T20:27:17.947Z",
      "archived": false
    }
  ],
  "paging": {
    "next": {
      "after": "33452",
      "link": "https://api.hubapi.com/crm/v3/objects/contacts?after=33452"
    }
  }
}
```

### Contact object

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | The contact's Record ID. |
| `properties` | object | Property name to string value. |
| `createdAt` | string (date-time) | When the contact was created. |
| `updatedAt` | string (date-time) | When the contact was last updated. |
| `archived` | boolean | Whether the contact is archived. |
