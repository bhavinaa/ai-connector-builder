STAGE: repair

You wrote the Airbyte low-code manifest below for the stream `$stream_name` (endpoint
`$endpoint`, page size $page_size, fixed query parameters $query_params, API key in
`{{ config['api_key'] }}`). When the harness validated and ran it, this happened:

--- RESULT START ---
$feedback
--- RESULT END ---

Fix the manifest so it validates, runs without errors and reads every page of records.
Keep `version: 6.0.0` and `type: DeclarativeSource`. Reply with the complete corrected
manifest in a single ```yaml code block and nothing else.

Current manifest:

```yaml
$manifest
```

--- DOCUMENTATION START ---
$docs
--- DOCUMENTATION END ---
