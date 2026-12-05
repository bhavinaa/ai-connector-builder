"""Runner behaviour against a real local HTTP server: caps, page counting, raw responses."""

from __future__ import annotations

import copy

from connector_eval.runner import run_manifest


def billing_manifest(base_url: str, path: str = "/billing/v1/patrons") -> dict:
    return {
        "version": "6.0.0",
        "type": "DeclarativeSource",
        "check": {"type": "CheckStream", "stream_names": ["patrons"]},
        "streams": [
            {
                "type": "DeclarativeStream",
                "name": "patrons",
                "primary_key": ["patron_ref"],
                "schema_loader": {"type": "InlineSchemaLoader", "schema": {"type": "object"}},
                "retriever": {
                    "type": "SimpleRetriever",
                    "requester": {
                        "type": "HttpRequester",
                        "url_base": base_url,
                        "path": path,
                        "http_method": "GET",
                        "authenticator": {
                            "type": "BearerAuthenticator",
                            "api_token": "{{ config['api_key'] }}",
                        },
                    },
                    "record_selector": {
                        "type": "RecordSelector",
                        "extractor": {"type": "DpathExtractor", "field_path": ["entries"]},
                    },
                    "paginator": {
                        "type": "DefaultPaginator",
                        "page_size_option": {
                            "type": "RequestOption",
                            "inject_into": "request_parameter",
                            "field_name": "max_items",
                        },
                        "page_token_option": {
                            "type": "RequestOption",
                            "inject_into": "request_parameter",
                            "field_name": "after_token",
                        },
                        "pagination_strategy": {
                            "type": "CursorPagination",
                            "page_size": 5,
                            "cursor_value": "{{ last_record['patron_ref'] }}",
                            "stop_condition": "{{ not response.more_available }}",
                        },
                    },
                },
            }
        ],
    }


def test_reads_all_pages_and_counts_requests(billing_server, capfd):
    run = run_manifest(billing_manifest(billing_server), {"api_key": "test-key"})
    assert run.ok
    assert len(run.records) == 23
    assert run.pages_fetched == 5
    assert not run.hit_page_cap and not run.hit_time_cap
    assert [r["status"] for r in run.responses] == [200] * 5
    assert "after_token=pat_0005" in run.responses[1]["url"]
    # CDK debug noise must not reach stdout.
    assert "Making outbound API request" not in capfd.readouterr().out


def test_auth_failure_is_an_error_message(billing_server):
    run = run_manifest(billing_manifest(billing_server), {"api_key": "wrong"})
    assert not run.ok and run.records == []
    assert any("401" in m for m in run.error_messages)
    assert run.responses[0]["status"] == 401


def test_page_cap_is_recorded_not_success(billing_server):
    manifest = billing_manifest(billing_server, path="/forever")
    run = run_manifest(manifest, {"api_key": "test-key"}, page_cap=4)
    assert run.hit_page_cap
    assert run.pages_fetched == 4
    assert run.error_messages == []  # the cap is a harness decision, not a connector error


def test_time_cap_is_recorded(billing_server):
    run = run_manifest(
        billing_manifest(billing_server), {"api_key": "test-key"}, time_cap_seconds=0
    )
    assert run.hit_time_cap and run.pages_fetched == 0


def test_link_header_is_captured(billing_server):
    manifest = copy.deepcopy(billing_manifest(billing_server, path="/links/items"))
    stream = manifest["streams"][0]
    stream["primary_key"] = ["item_no"]
    retriever = stream["retriever"]
    retriever["requester"]["authenticator"] = {
        "type": "ApiKeyAuthenticator",
        "api_token": "{{ config['api_key'] }}",
        "inject_into": {
            "type": "RequestOption",
            "inject_into": "header",
            "field_name": "X-Shop-Token",
        },
    }
    retriever["record_selector"]["extractor"]["field_path"] = ["purchases"]
    retriever["paginator"] = {
        "type": "DefaultPaginator",
        "page_size_option": {
            "type": "RequestOption",
            "inject_into": "request_parameter",
            "field_name": "per",
        },
        "page_token_option": {"type": "RequestPath"},
        "pagination_strategy": {
            "type": "CursorPagination",
            "page_size": 3,
            "cursor_value": "{{ headers['link']['next']['url'] }}",
            "stop_condition": "{{ 'next' not in headers['link'] }}",
        },
    }
    run = run_manifest(manifest, {"api_key": "test-key"})
    assert run.ok, run.error_messages
    assert [r["item_no"] for r in run.records] == list(range(1, 8))
    assert run.responses[0]["link"] is not None and 'rel="next"' in run.responses[0]["link"]
    assert run.responses[-1]["link"] is None
