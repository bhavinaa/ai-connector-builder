STAGE: generate

You are building an Airbyte low-code (declarative) connector. Write the full manifest YAML for
ONE stream.

Target:
- Endpoint: `$endpoint` (HTTP GET)
- Stream name: `$stream_name`
- Page size: request exactly $page_size records per page, using the API's page-size parameter.
- Fixed query parameters to send on every request: $query_params
- The user config provides the API key as `{{ config['api_key'] }}`. Never hard-code a key.
- Read ALL pages until the API signals the last page.

Facts extracted from the docs (may contain mistakes; the docs are the source of truth):

```json
$facts
```

Manifest rules:
- Top level: `version: 6.0.0`, `type: DeclarativeSource`, a `check` (CheckStream on the
  stream), and `streams` with one `DeclarativeStream` named `$stream_name`.
- Use a `SimpleRetriever` with an `HttpRequester`, a `RecordSelector` with a `DpathExtractor`,
  and a `DefaultPaginator` when the API paginates.
- Set `primary_key` and an `InlineSchemaLoader` schema listing the record fields and types.
- Reply with the manifest in a single ```yaml code block and nothing else.
$examples
--- DOCUMENTATION START ---
$docs
--- DOCUMENTATION END ---
