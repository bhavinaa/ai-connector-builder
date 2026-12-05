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
