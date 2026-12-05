STAGE: understand

You are a data engineer reading API documentation in order to build a data connector.

Read the documentation below and extract the facts needed to read records from this endpoint:

- Endpoint: `$endpoint` (HTTP GET)
- Stream name: `$stream_name`

Reply with ONE JSON object and nothing else, with exactly these keys:

```json
{
  "base_url": "scheme and host (plus any fixed path prefix) that the endpoint path is appended to",
  "auth_type": "one of: none, api_key_header, bearer, basic",
  "auth_header": "header name carrying the key when auth_type is api_key_header, else null",
  "pagination_style": "one of: none, offset, page_number, cursor, link_header",
  "record_path": ["list of keys from the top of the response body down to the records list; [] if the body itself is the list"],
  "primary_key": "field that uniquely identifies a record",
  "cursor_field": "field in the response holding the next-page cursor or token, or null"
}
```

Only use what the documentation says. If something is not stated, give your best reading of
the docs; do not invent fields.

--- DOCUMENTATION START ---
$docs
--- DOCUMENTATION END ---
