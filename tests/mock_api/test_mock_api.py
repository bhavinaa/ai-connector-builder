"""The mock API follows mock_api/CONTRACT.md: auth, pagination styles, last-page signals."""

from __future__ import annotations

import httpx
import pytest

from mock_api import data

KEY = "test-key"

# target name -> (path, headers that authenticate)
TARGETS = {
    "mock_billing": ("/billing/v1/patrons", {"Authorization": f"Bearer {KEY}"}),
    "mock_crm": ("/crm/v3/objects/accounts", {"Authorization": f"Bearer {KEY}"}),
    "mock_orders": ("/shop/api/purchases.json", {"X-Shop-Token": KEY}),
    "mock_tickets": ("/helpdesk/api/cases", {"X-Helpdesk-Key": KEY}),
    "mock_internal": ("/internal/v2/reports/shipments", {"X-Internal-Auth": KEY}),
}


def _client(mock_api, name) -> tuple[httpx.Client, str]:
    path, headers = TARGETS[name]
    return httpx.Client(headers=headers), mock_api.base_url + path


def test_health_needs_no_auth(mock_api):
    assert httpx.get(f"{mock_api.base_url}/health").json() == {"ok": True}


@pytest.mark.parametrize("name", TARGETS)
def test_missing_or_wrong_key_is_401(mock_api, name):
    path, headers = TARGETS[name]
    url = mock_api.base_url + path
    assert httpx.get(url).status_code == 401
    wrong = {k: v.replace(KEY, "nope") for k, v in headers.items()}
    response = httpx.get(url, headers=wrong)
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized"}


def test_auth_style_is_not_interchangeable(mock_api):
    # A bearer token must not work where a custom header is required.
    path, _ = TARGETS["mock_internal"]
    response = httpx.get(mock_api.base_url + path, headers={"Authorization": f"Bearer {KEY}"})
    assert response.status_code == 401


def test_data_is_deterministic():
    assert data.billing_patrons() == data.billing_patrons()
    assert data.crm_accounts() == data.crm_accounts()
    assert data.orders_purchases() == data.orders_purchases()
    assert data.tickets_cases() == data.tickets_cases()
    assert data.internal_shipments() == data.internal_shipments()


def test_record_counts_match_contract():
    assert len(data.PATRONS) == 23
    assert len(data.ACCOUNTS) == 17
    assert len(data.PURCHASES) == 26
    assert len(data.CASES) == 31
    assert len(data.SHIPMENTS) == 20


def test_billing_cursor_from_last_record(mock_api):
    client, url = _client(mock_api, "mock_billing")
    pages, params = [], {"max_items": 5}
    while True:
        body = client.get(url, params=params).json()
        pages.append(body["entries"])
        if not body["more_available"]:
            break
        params["after_token"] = body["entries"][-1]["patron_ref"]
    assert [len(p) for p in pages] == [5, 5, 5, 5, 3]
    assert [r["patron_ref"] for p in pages for r in p] == [r["patron_ref"] for r in data.PATRONS]


def test_billing_rejects_unknown_cursor(mock_api):
    client, url = _client(mock_api, "mock_billing")
    assert client.get(url, params={"after_token": "pat_9999"}).status_code == 400


def test_crm_continuation_absent_on_last_page(mock_api):
    client, url = _client(mock_api, "mock_crm")
    pages, params = [], {"count": 5}
    while True:
        body = client.get(url, params=params).json()
        pages.append(body)
        if "continuation" not in body:
            break
        params["resume"] = body["continuation"]["next"]["resume"]
    assert [len(p["items"]) for p in pages] == [5, 5, 5, 2]
    assert all("continuation" in p for p in pages[:-1])


def test_orders_link_header(mock_api):
    client, url = _client(mock_api, "mock_orders")
    sizes, params = [], {"per": 5}
    while url:
        response = client.get(url, params=params)
        sizes.append(len(response.json()["purchases"]))
        url = response.links.get("next", {}).get("url")
        params = None
    assert sizes == [5, 5, 5, 5, 5, 1]


def test_orders_last_page_has_no_link_header(mock_api):
    client, url = _client(mock_api, "mock_orders")
    response = client.get(url, params={"per": 100})
    assert len(response.json()["purchases"]) == 26
    assert "link" not in response.headers


def test_orders_tolerates_repeated_page_size(mock_api):
    # The pinned CDK can append `per` again to a full next-URL (SPIKE.md); it must still work.
    client, url = _client(mock_api, "mock_orders")
    next_url = client.get(url, params={"per": 5}).links["next"]["url"]
    second = client.get(next_url + "&per=5").json()["purchases"]
    assert [r["purchase_no"] for r in second] == [1006, 1007, 1008, 1009, 1010]


def test_tickets_offset_with_short_last_page(mock_api):
    client, url = _client(mock_api, "mock_tickets")
    sizes = []
    for skip in range(0, 40, 5):
        body = client.get(url, params={"take": 5, "skip": skip}).json()
        assert body["total_cases"] == 31
        sizes.append(len(body["cases"]))
    assert sizes == [5, 5, 5, 5, 5, 5, 1, 0]


def test_internal_empty_page_after_exact_multiple(mock_api):
    client, url = _client(mock_api, "mock_internal")
    pages, params = [], {"batch": 5}
    while True:
        body = client.get(url, params=params).json()
        pages.append(body)
        token = body["meta"]["continuation_token"]
        if token is None:
            break
        params["token"] = token
    assert [len(p["result"]["payload"]["rows"]) for p in pages] == [5, 5, 5, 5, 0]


def test_internal_short_page_ends_with_null_token(mock_api):
    client, url = _client(mock_api, "mock_internal")
    params = {"batch": 7}
    sizes = []
    while True:
        body = client.get(url, params=params).json()
        sizes.append(len(body["result"]["payload"]["rows"]))
        token = body["meta"]["continuation_token"]
        if token is None:
            break
        params["token"] = token
    assert sizes == [7, 7, 6]  # a short page ends the report; no extra empty page


@pytest.mark.parametrize(
    ("name", "param"),
    [("mock_crm", "resume"), ("mock_orders", "page_info"), ("mock_internal", "token")],
)
def test_garbage_tokens_are_400(mock_api, name, param):
    client, url = _client(mock_api, name)
    assert client.get(url, params={param: "not-a-token"}).status_code == 400
