# Week-1 tooling spike notes

Verified on airbyte-cdk 7.49.0, Python 3.11.

- **Run a manifest in-process:** `ConcurrentDeclarativeSource(source_config=manifest, config=...)`
  then `airbyte_cdk.test.entrypoint_wrapper.discover/read`. See `src/connector_eval/runner.py`.
  A PokeAPI manifest read 1,351 records across 68 pages in about 6 seconds.
- **Static validation** happens when the source is constructed: an invalid manifest raises.
- **Manifest version:** `version: 6.0.0` with `type: DeclarativeSource` validates.
- **Errors** arrive as TRACE messages in the output (`output.errors`), not as Python exceptions.
- **Debug logs** (every request URL and response body) are printed to stdout; useful for
  counting pages and capturing raw responses, but must be captured/suppressed by the runner.
- **Gotcha found:** with `CursorPagination` following a full `next` URL plus a
  `page_size_option`, the CDK appends the page-size param again (`?limit=11&limit=20`). Silent
  quirks like this are exactly what the grader must catch.
