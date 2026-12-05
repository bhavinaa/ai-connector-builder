"""Runner behaviour against the local mock API: caps, page counting, raw responses."""

from __future__ import annotations

import yaml

from connector_eval.runner import run_manifest
from connector_eval.types import REPO_ROOT

KEY = {"api_key": "test-key"}


def reference(mock_api, name: str) -> dict:
    path = REPO_ROOT / "reference_connectors" / f"{name}.yaml"
    return mock_api.rebase(yaml.safe_load(path.read_text()))


def test_reads_all_pages_and_counts_requests(mock_api, capfd):
    run = run_manifest(reference(mock_api, "mock_billing"), KEY)
    assert run.ok
    assert len(run.records) == 23
    assert run.pages_fetched == 5  # 23 records at page size 5
    assert not run.hit_page_cap and not run.hit_time_cap
    assert [r["status"] for r in run.responses] == [200] * 5
    assert "after_token=pat_0005" in run.responses[1]["url"]
    assert run.responses[-1]["body"]["more_available"] is False
    # CDK debug noise must not reach stdout.
    assert "Making outbound API request" not in capfd.readouterr().out


def test_auth_failure_is_an_error_message(mock_api):
    run = run_manifest(reference(mock_api, "mock_billing"), {"api_key": "wrong"})
    assert not run.ok and run.records == []
    assert any("401" in m for m in run.error_messages)
    assert run.responses[0]["status"] == 401  # captured even though the CDK raised


def test_page_cap_is_recorded_not_success(mock_api):
    run = run_manifest(reference(mock_api, "mock_billing"), KEY, page_cap=2)
    assert run.hit_page_cap
    assert run.pages_fetched == 2 and len(run.records) == 10
    assert run.error_messages == []  # the cap is a harness decision, not a connector error


def test_time_cap_is_recorded(mock_api):
    run = run_manifest(reference(mock_api, "mock_billing"), KEY, time_cap_seconds=0)
    assert run.hit_time_cap and run.pages_fetched == 0


def test_link_header_is_captured(mock_api):
    run = run_manifest(reference(mock_api, "mock_orders"), KEY)
    assert run.ok, run.error_messages
    assert len(run.records) == 26
    assert 'rel="next"' in run.responses[0]["link"]
    assert run.responses[-1]["link"] is None  # absent on the last page


def test_requests_to_other_hosts_are_blocked(mock_api):
    run = run_manifest(reference(mock_api, "mock_billing"), KEY, allowed_hosts={"api.example.com"})
    assert not run.ok and run.records == [] and run.pages_fetched == 0
    assert any("blocked by the harness" in m for m in run.error_messages)

    allowed = run_manifest(reference(mock_api, "mock_billing"), KEY, allowed_hosts={"127.0.0.1"})
    assert allowed.ok and len(allowed.records) == 23


def test_oauth_refresh_to_other_host_is_blocked(mock_api):
    manifest = reference(mock_api, "mock_billing")
    manifest["streams"][0]["retriever"]["requester"]["authenticator"] = {
        "type": "OAuthAuthenticator",
        "token_refresh_endpoint": "http://evil.example.invalid/token",
        "client_id": "x",
        "client_secret": "y",
        "refresh_token": "z",
    }
    run = run_manifest(manifest, KEY, allowed_hosts={"127.0.0.1"})
    assert not run.ok and run.records == []
    assert any("blocked by the harness" in m for m in run.error_messages), run.error_messages
