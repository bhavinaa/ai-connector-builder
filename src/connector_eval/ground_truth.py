"""Collect ground truth for each eval target by calling the API directly (DD-03).

No Airbyte and no AI: each target has a small, hand-written fetch function that follows that
API's pagination with plain httpx. The result is written to ground_truth/<name>.json in the
GroundTruth format, so the scorer can compare a connector's records against it.

Usage:
    python -m connector_eval.ground_truth --mocks          # all 5 mocks (start the mock API first)
    python -m connector_eval.ground_truth stripe github    # real targets; needs their API keys
    python -m connector_eval.ground_truth --mocks --base-url http://127.0.0.1:9000
"""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import httpx

from connector_eval.types import REPO_ROOT, ApiConfig, GroundTruth

MOCK_API_KEY = "test-key"
MAX_PAGES = 50  # safety cap so a bug can't loop forever

Records = list[dict[str, Any]]
# A fetcher returns (records, number_of_http_requests_made).
Fetcher = Callable[[httpx.Client, ApiConfig, str], tuple[Records, int]]

# Fields checked per target: their JSON type goes into required_fields, and their values into
# spot_checks. Kept short for real APIs, whose records have dozens of fields.
CHECK_FIELDS: dict[str, list[str]] = {
    "mock_billing": ["patron_ref", "amount_minor", "signup_epoch", "standing"],
    "mock_crm": ["uid", "props", "created_iso"],
    "mock_orders": ["purchase_no", "total_str", "buyer_email", "placed"],
    "mock_tickets": ["case_key", "headline", "urgency", "opened_at"],
    "mock_internal": ["shipment_uuid", "weight_g", "dest_code", "shipped_ts"],
    "stripe": ["id", "created", "email"],
    "hubspot": ["id", "properties", "createdAt"],
    "github": ["id", "number", "title", "created_at"],
    "lemonsqueezy": ["id", "type", "attributes"],
    "attio": ["id", "created_at"],
}


def get_path(record: dict[str, Any], dotted: str) -> Any:
    """Read a possibly nested field, e.g. get_path(r, "id.record_id")."""
    value: Any = record
    for part in dotted.split("."):
        value = value[part]
    return value


def json_type(value: Any) -> str:
    """Name of the JSON Schema type for a Python value."""
    if value is None:
        return "null"
    if isinstance(value, bool):  # check before int: bool is a subclass of int in Python
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _get_json(client: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
    response = client.get(url, **kwargs)
    response.raise_for_status()
    return response


# ---------- mock targets ----------


def fetch_mock_billing(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    params: dict[str, Any] = {"max_items": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["entries"]
        if not body["more_available"]:
            return records, page
        params["after_token"] = body["entries"][-1]["patron_ref"]
    raise RuntimeError("page cap hit")


def fetch_mock_crm(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    params: dict[str, Any] = {"count": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["items"]
        if "continuation" not in body:
            return records, page
        params["resume"] = body["continuation"]["next"]["resume"]
    raise RuntimeError("page cap hit")


def fetch_mock_orders(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    url: str | None = base_url + cfg.endpoint
    params: dict[str, Any] | None = {"per": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        response = _get_json(client, url, params=params)
        records += response.json()["purchases"]
        url = response.links.get("next", {}).get("url")  # httpx parses the Link header
        if url is None:
            return records, page
        params = None  # the next URL already carries every query parameter
    raise RuntimeError("page cap hit")


def fetch_mock_tickets(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    for page in range(1, MAX_PAGES + 1):
        params = {"take": cfg.page_size, "skip": len(records)}
        rows = _get_json(client, base_url + cfg.endpoint, params=params).json()["cases"]
        records += rows
        if len(rows) < cfg.page_size:  # a short (or empty) page is the last one
            return records, page
    raise RuntimeError("page cap hit")


def fetch_mock_internal(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    params: dict[str, Any] = {"batch": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["result"]["payload"]["rows"]
        token = body["meta"]["continuation_token"]
        if token is None:
            return records, page
        params["token"] = token
    raise RuntimeError("page cap hit")


# ---------- real targets (need API keys; not run in CI) ----------


def fetch_stripe(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    params: dict[str, Any] = {**cfg.query_params, "limit": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["data"]
        if not body["has_more"]:
            return records, page
        params["starting_after"] = body["data"][-1]["id"]
    raise RuntimeError("page cap hit")


def fetch_hubspot(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    params: dict[str, Any] = {**cfg.query_params, "limit": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["results"]
        after = body.get("paging", {}).get("next", {}).get("after")
        if after is None:
            return records, page
        params["after"] = after
    raise RuntimeError("page cap hit")


def fetch_github(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    url: str | None = base_url + cfg.endpoint
    params: dict[str, Any] | None = {**cfg.query_params, "per_page": cfg.page_size}
    for page in range(1, MAX_PAGES + 1):
        response = _get_json(client, url, params=params)
        records += response.json()
        url = response.links.get("next", {}).get("url")
        if url is None:
            return records, page
        params = None
    raise RuntimeError("page cap hit")


def fetch_lemonsqueezy(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    for page in range(1, MAX_PAGES + 1):
        params = {**cfg.query_params, "page[number]": page, "page[size]": cfg.page_size}
        body = _get_json(client, base_url + cfg.endpoint, params=params).json()
        records += body["data"]
        if "next" not in body.get("links", {}):
            return records, page
    raise RuntimeError("page cap hit")


def fetch_attio(client: httpx.Client, cfg: ApiConfig, base_url: str) -> tuple[Records, int]:
    records: Records = []
    for page in range(1, MAX_PAGES + 1):
        body = {
            **cfg.query_params,
            "limit": cfg.page_size,
            "offset": len(records),
            # A fixed sort keeps offsets stable between pages.
            "sorts": [{"direction": "asc", "attribute": "created_at"}],
        }
        response = client.post(base_url + cfg.endpoint, json=body)
        response.raise_for_status()
        rows = response.json()["data"]
        records += rows
        if len(rows) < cfg.page_size:
            return records, page
    raise RuntimeError("page cap hit")


FETCHERS: dict[str, Fetcher] = {
    "mock_billing": fetch_mock_billing,
    "mock_crm": fetch_mock_crm,
    "mock_orders": fetch_mock_orders,
    "mock_tickets": fetch_mock_tickets,
    "mock_internal": fetch_mock_internal,
    "stripe": fetch_stripe,
    "hubspot": fetch_hubspot,
    "github": fetch_github,
    "lemonsqueezy": fetch_lemonsqueezy,
    "attio": fetch_attio,
}


def auth_headers(cfg: ApiConfig, api_key: str) -> dict[str, str]:
    """Headers that authenticate one request, based on the target's documented auth."""
    headers = {}
    if cfg.name == "lemonsqueezy":
        headers["Accept"] = "application/vnd.api+json"
        headers["Content-Type"] = "application/vnd.api+json"  # the docs require it on every request
    if cfg.name == "github":
        headers["Accept"] = "application/vnd.github+json"
    if not api_key:
        return headers
    if cfg.expected.auth_type in ("bearer", "basic"):
        # Stripe documents Basic auth but also accepts a Bearer token, which is simpler here.
        headers["Authorization"] = f"Bearer {api_key}"
    elif cfg.expected.auth_type == "api_key_header":
        headers[cfg.expected.auth_header or "X-Api-Key"] = api_key
    return headers


def _field_type(records: Records, field: str) -> str:
    """JSON type of a field, from its first non-null value (nullable fields like Stripe's email)."""
    for record in records:
        if record.get(field) is not None:
            return json_type(record[field])
    return "null"


def build_ground_truth(cfg: ApiConfig, records: Records, pages: int) -> GroundTruth:
    """Turn the raw records into a GroundTruth answer key."""
    if not records:
        raise ValueError(f"{cfg.name}: no records collected")
    fields = CHECK_FIELDS[cfg.name]
    ids = [str(get_path(r, cfg.expected.primary_key)) for r in records]
    # Spot-check the first, middle and last record: a wrong mapping usually shows on all three.
    picks = {0, len(records) // 2, len(records) - 1}
    spot_checks = {ids[i]: {f: records[i][f] for f in fields} for i in sorted(picks)}
    return GroundTruth(
        api_name=cfg.name,
        ids=ids,
        count=len(records),
        pages_expected=pages,
        spot_checks=spot_checks,
        required_fields={f: _field_type(records, f) for f in fields},
        collected_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def collect(cfg: ApiConfig, base_url: str | None = None, api_key: str | None = None) -> GroundTruth:
    """Query one target directly and return its ground truth."""
    if api_key is None:
        api_key = MOCK_API_KEY if cfg.is_mock else os.environ.get(cfg.secret_env or "", "")
    if not cfg.is_mock and not api_key and cfg.name != "github":
        raise RuntimeError(f"{cfg.name}: set ${cfg.secret_env} to collect ground truth")
    base_url = (base_url or cfg.expected.base_url).rstrip("/")
    with httpx.Client(headers=auth_headers(cfg, api_key), timeout=30) as client:
        records, pages = FETCHERS[cfg.name](client, cfg, base_url)
    truth = build_ground_truth(cfg, records, pages)
    if truth.pages_expected < 3:
        raise ValueError(f"{cfg.name}: only {truth.pages_expected} pages; DD-18 needs >= 3")
    return truth


def write(truth: GroundTruth, cfg: ApiConfig) -> None:
    cfg.ground_truth_path.write_text(json.dumps(asdict(truth), indent=2) + "\n")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="target names, e.g. mock_billing stripe")
    parser.add_argument("--mocks", action="store_true", help="collect all 5 mock targets")
    parser.add_argument("--base-url", help="override the base URL (mock targets only)")
    args = parser.parse_args(argv)

    names = list(args.names)
    if args.mocks:
        names += [n for n in FETCHERS if n.startswith("mock_")]
    if not names:
        parser.error("give target names or --mocks")

    for name in names:
        cfg = ApiConfig.load(REPO_ROOT / "apis" / f"{name}.yaml")
        truth = collect(cfg, base_url=args.base_url if cfg.is_mock else None)
        write(truth, cfg)
        print(f"{name}: {truth.count} records over {truth.pages_expected} pages")


if __name__ == "__main__":
    main()
