import pytest

from connector_eval.runner import (
    DEFAULT_SPEC,
    CapReached,
    _RequestRecorder,
    run_manifest,
    validate_manifest,
    with_default_spec,
)

VALID = {
    "version": "6.0.0",
    "type": "DeclarativeSource",
    "check": {"type": "CheckStream", "stream_names": ["s"]},
    "streams": [
        {
            "type": "DeclarativeStream",
            "name": "s",
            "schema_loader": {"type": "InlineSchemaLoader", "schema": {"type": "object"}},
            "retriever": {
                "type": "SimpleRetriever",
                "requester": {"type": "HttpRequester", "url_base": "http://x", "path": "/s"},
                "record_selector": {
                    "type": "RecordSelector",
                    "extractor": {"type": "DpathExtractor", "field_path": []},
                },
            },
        }
    ],
}


def test_default_spec_added_only_when_missing():
    assert with_default_spec(VALID)["spec"] == DEFAULT_SPEC
    custom = {**VALID, "spec": {"type": "Spec", "connection_specification": {}}}
    assert with_default_spec(custom)["spec"] is custom["spec"]
    assert "spec" not in VALID  # input not modified


def test_valid_manifest_passes_static_validation():
    assert validate_manifest(VALID) is None


def test_invalid_manifest_reports_the_cause():
    broken = {**VALID, "streams": [{**VALID["streams"][0], "retriever": {"type": "Nope"}}]}
    error = validate_manifest(broken)
    assert error is not None and "Cause:" in error


def test_non_mapping_manifest_is_a_validation_error():
    run = run_manifest(["not", "a", "dict"], {})  # type: ignore[arg-type]
    assert run.validation_error and not run.ok and run.pages_fetched == 0


def test_recorder_enforces_page_cap():
    recorder = _RequestRecorder(page_cap=2, time_cap_seconds=60)
    recorder.before_request()
    recorder.before_request()
    with pytest.raises(CapReached):
        recorder.before_request()
    assert recorder.pages == 2 and recorder.hit_page_cap and not recorder.hit_time_cap


def test_recorder_enforces_time_cap():
    recorder = _RequestRecorder(page_cap=10, time_cap_seconds=-1)
    with pytest.raises(CapReached):
        recorder.before_request()
    assert recorder.hit_time_cap and recorder.pages == 0


def _serve(handler_cls):
    import http.server
    import threading

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_redirect_hops_are_counted_and_recorded_once():
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/old"):
                self.send_response(302)
                self.send_header("Location", "/new")
                self.end_headers()
                return
            body = b'{"items": [{"id": 1}]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = _serve(Handler)
    manifest = {**VALID, "streams": [dict(VALID["streams"][0])]}
    stream = manifest["streams"][0]
    stream["retriever"] = {
        **stream["retriever"],
        "requester": {
            "type": "HttpRequester",
            "url_base": f"http://127.0.0.1:{server.server_port}",
            "path": "/old",
        },
        "record_selector": {
            "type": "RecordSelector",
            "extractor": {"type": "DpathExtractor", "field_path": ["items"]},
        },
    }
    try:
        run = run_manifest(manifest, {})
        assert run.ok and run.records == [{"id": 1}]
        assert run.pages_fetched == 2  # the redirect hop counts as a request
        assert [r["status"] for r in run.responses] == [302, 200]

        capped = run_manifest(manifest, {}, page_cap=1)
        assert capped.hit_page_cap and capped.records == []
    finally:
        server.shutdown()


def test_stalled_request_times_out():
    import http.server
    import time

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            time.sleep(5)

        def log_message(self, *args):
            pass

    server = _serve(Slow)
    manifest = {**VALID, "streams": [dict(VALID["streams"][0])]}
    stream = manifest["streams"][0]
    stream["retriever"] = {
        **stream["retriever"],
        "requester": {
            "type": "HttpRequester",
            "url_base": f"http://127.0.0.1:{server.server_port}",
            "path": "/s",
        },
    }
    try:
        started = time.monotonic()
        run = run_manifest(manifest, {}, time_cap_seconds=1)
        assert time.monotonic() - started < 4.5  # not stuck for the full 5 s sleep
        assert not run.records
    finally:
        server.shutdown()
