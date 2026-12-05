"""Shared setup for the grader tests ("test the tester", DD-28).

Provides, for each mock target: its ApiConfig, its ground truth, and a way to run a manifest
against the mock API while recording the raw HTTP responses.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Any

import httpx
import pytest

from connector_eval.types import REPO_ROOT, ApiConfig, ExpectedFacts, GroundTruth

DEFAULT_MOCK_URL = "http://127.0.0.1:8765"
API_KEY = "test-key"

# Facts for each mock, copied from mock_api/CONTRACT.md. Used only when apis/<name>.yaml
# doesn't exist yet.
_CONTRACT = {
    "mock_billing": dict(
        endpoint="/billing/v1/patrons",
        stream="patrons",
        auth="bearer",
        header=None,
        style="cursor",
        path=["entries"],
        pk="patron_ref",
        cursor="patron_ref",
        fields={
            "patron_ref": "string",
            "amount_minor": "integer",
            "signup_epoch": "integer",
            "standing": "string",
        },
    ),
    "mock_crm": dict(
        endpoint="/crm/v3/objects/accounts",
        stream="accounts",
        auth="bearer",
        header=None,
        style="cursor",
        path=["items"],
        pk="uid",
        cursor="resume",
        fields={"uid": "string", "props": "object", "created_iso": "string"},
    ),
    "mock_orders": dict(
        endpoint="/shop/api/purchases.json",
        stream="purchases",
        auth="api_key_header",
        header="X-Shop-Token",
        style="link_header",
        path=["purchases"],
        pk="purchase_no",
        cursor=None,
        fields={
            "purchase_no": "integer",
            "total_str": "string",
            "buyer_email": "string",
            "placed": "string",
        },
    ),
    "mock_tickets": dict(
        endpoint="/helpdesk/api/cases",
        stream="cases",
        auth="api_key_header",
        header="X-Helpdesk-Key",
        style="offset",
        path=["cases"],
        pk="case_key",
        cursor=None,
        fields={
            "case_key": "string",
            "headline": "string",
            "urgency": "integer",
            "opened_at": "string",
        },
    ),
    "mock_internal": dict(
        endpoint="/internal/v2/reports/shipments",
        stream="shipments",
        auth="api_key_header",
        header="X-Internal-Auth",
        style="cursor",
        path=["result", "payload", "rows"],
        pk="shipment_uuid",
        cursor="continuation_token",
        fields={
            "shipment_uuid": "string",
            "weight_g": "integer",
            "dest_code": "string",
            "shipped_ts": "integer",
        },
    ),
}
MOCK_TARGETS = sorted(_CONTRACT)


def load_config(name: str) -> ApiConfig:
    """apis/<name>.yaml if present, else a config built from CONTRACT.md."""
    path = REPO_ROOT / "apis" / f"{name}.yaml"
    if path.exists():
        return ApiConfig.load(path)
    c = _CONTRACT[name]
    return ApiConfig(
        name=name,
        group="mock",
        category="mock",
        is_mock=True,
        in_airbyte_catalog=False,
        docs_path=f"apis/docs/{name}.md",
        endpoint=c["endpoint"],
        stream_name=c["stream"],
        page_size=5,
        query_params={},
        expected=ExpectedFacts(
            base_url=DEFAULT_MOCK_URL,
            auth_type=c["auth"],
            pagination_style=c["style"],
            record_path=c["path"],
            primary_key=c["pk"],
            auth_header=c["header"],
            cursor_field=c["cursor"],
        ),
    )


def _auth_headers(name: str) -> dict[str, str]:
    c = _CONTRACT[name]
    if c["auth"] == "bearer":
        return {"Authorization": f"Bearer {API_KEY}"}
    return {c["header"]: API_KEY}


def _walk_mock(base_url: str, name: str) -> tuple[list[dict[str, Any]], int]:
    """Read every record straight from the mock with plain HTTP, following CONTRACT.md.

    This is an independent answer key: it doesn't use the CDK or any manifest.
    Returns (records, pages fetched).
    """
    client = httpx.Client(base_url=base_url, headers=_auth_headers(name), timeout=10)
    endpoint = _CONTRACT[name]["endpoint"]
    records: list[dict[str, Any]] = []
    pages = 0
    params: dict[str, Any] = {}
    url = endpoint
    while pages < 100:
        pages += 1
        if name == "mock_billing":
            body = client.get(url, params={"max_items": 5, **params}).raise_for_status().json()
            records += body["entries"]
            if not body["more_available"]:
                break
            params = {"after_token": body["entries"][-1]["patron_ref"]}
        elif name == "mock_crm":
            body = client.get(url, params={"count": 5, **params}).raise_for_status().json()
            records += body["items"]
            if "continuation" not in body:
                break
            params = {"resume": body["continuation"]["next"]["resume"]}
        elif name == "mock_orders":
            # The first request sets the page size; later ones follow the Link URL as-is.
            resp = client.get(url, params=None if pages > 1 else {"per": 5}).raise_for_status()
            records += resp.json()["purchases"]
            if "next" not in resp.links:
                break
            url = resp.links["next"]["url"]
        elif name == "mock_tickets":
            skip = len(records)
            body = client.get(url, params={"take": 5, "skip": skip}).raise_for_status().json()
            records += body["cases"]
            if len(body["cases"]) < 5:
                break
        elif name == "mock_internal":
            body = client.get(url, params={"batch": 5, **params}).raise_for_status().json()
            records += body["result"]["payload"]["rows"]
            token = body["meta"]["continuation_token"]
            if not token:
                break
            params = {"token": token}
    return records, pages


def load_ground_truth(base_url: str, name: str) -> GroundTruth:
    """ground_truth/<name>.json if present, else derived by walking the mock directly."""
    path = REPO_ROOT / "ground_truth" / f"{name}.json"
    if path.exists():
        return GroundTruth(**json.loads(path.read_text()))
    records, pages = _walk_mock(base_url, name)
    pk = _CONTRACT[name]["pk"]
    fields = _CONTRACT[name]["fields"]
    spot = {
        str(r[pk]): {f: r[f] for f in fields if f != pk}
        for r in (records[0], records[len(records) // 2], records[-1])
    }
    return GroundTruth(
        api_name=name,
        ids=[str(r[pk]) for r in records],
        count=len(records),
        pages_expected=pages,
        spot_checks=spot,
        required_fields=fields,
        collected_at="derived",
    )


@pytest.fixture(scope="session")
def mock_url(request) -> str:
    """Base URL of a running mock API.

    Uses the mock fixture from tests/conftest.py if one exists, else a server already running
    at $MOCK_API_URL. Skips when neither is available.
    """
    for fixture_name in (
        "mock_api",
        "mock_api_server",
        "mock_server",
        "mock_api_url",
        "mock_base_url",
    ):
        try:
            value = request.getfixturevalue(fixture_name)
        except pytest.FixtureLookupError:
            continue
        url = value if isinstance(value, str) else getattr(value, "base_url", None)
        if url:
            return str(url).rstrip("/")
        return DEFAULT_MOCK_URL
    url = os.environ.get("MOCK_API_URL")
    if url:
        try:
            httpx.get(f"{url}/health", timeout=2).raise_for_status()
        except httpx.HTTPError as exc:
            pytest.skip(f"MOCK_API_URL={url} is not reachable: {exc}")
        return url.rstrip("/")
    pytest.skip("No mock API: tests/conftest.py has no mock fixture yet and MOCK_API_URL is unset")


@contextmanager
def capture_http():
    """Record every HTTP response the CDK receives, in the RunResult.responses shape.

    A fallback for runners that don't capture raw responses themselves.
    """
    import requests.adapters

    captured: list[dict[str, Any]] = []
    original = requests.adapters.HTTPAdapter.send

    def send(self, req, *args, **kwargs):
        resp = original(self, req, *args, **kwargs)
        try:
            body: Any = resp.json()
        except ValueError:
            body = resp.text
        captured.append(
            {
                "url": req.url,
                "status": resp.status_code,
                "headers": dict(resp.headers),
                "body": body,
            }
        )
        return resp

    requests.adapters.HTTPAdapter.send = send
    try:
        yield captured
    finally:
        requests.adapters.HTTPAdapter.send = original
