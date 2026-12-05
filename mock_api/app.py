"""FastAPI app serving the 5 mock targets described in mock_api/CONTRACT.md.

Each endpoint checks its own auth style and implements one pagination style. All data comes
from `mock_api.data`, so responses are deterministic.
"""

from __future__ import annotations

import base64
from typing import Any

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse

from mock_api import data

API_KEY = "test-key"
MAX_PAGE_SIZE = 100

app = FastAPI(title="connector-eval mock API", docs_url=None, redoc_url=None, openapi_url=None)


class Unauthorized(Exception):
    """Raised when a request has a missing or wrong key."""


@app.exception_handler(Unauthorized)
async def _unauthorized(_request: Request, _exc: Unauthorized) -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": "unauthorized"})


def _check_bearer(authorization: str | None) -> None:
    if authorization != f"Bearer {API_KEY}":
        raise Unauthorized()


def _check_key(value: str | None) -> None:
    if value != API_KEY:
        raise Unauthorized()


def _bad_request(message: str) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": message})


# Opaque tokens hide a plain offset, so clients must echo them back rather than compute them.
def _encode_token(prefix: str, offset: int) -> str:
    return base64.urlsafe_b64encode(f"{prefix}:{offset}".encode()).decode().rstrip("=")


def _decode_token(prefix: str, token: str) -> int | None:
    try:
        padded = token + "=" * (-len(token) % 4)
        found_prefix, offset = base64.urlsafe_b64decode(padded).decode().split(":")
        if found_prefix != prefix:
            return None
        return int(offset)
    except (ValueError, UnicodeDecodeError):
        return None


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


# Cursor taken from the last record: ?max_items=N&after_token=<patron_ref>
@app.get("/billing/v1/patrons")
def billing_patrons(
    max_items: int = Query(10, ge=1, le=MAX_PAGE_SIZE),
    after_token: str | None = None,
    authorization: str | None = Header(None),
) -> Any:
    _check_bearer(authorization)
    start = 0
    if after_token is not None:
        refs = [r["patron_ref"] for r in data.PATRONS]
        if after_token not in refs:
            return _bad_request("unknown after_token")
        start = refs.index(after_token) + 1
    page = data.PATRONS[start : start + max_items]
    return {"entries": page, "more_available": start + max_items < len(data.PATRONS)}


# Opaque cursor: ?count=N&resume=<token>; `continuation` is absent on the last page.
@app.get("/crm/v3/objects/accounts")
def crm_accounts(
    count: int = Query(10, ge=1, le=MAX_PAGE_SIZE),
    resume: str | None = None,
    authorization: str | None = Header(None),
) -> Any:
    _check_bearer(authorization)
    start = 0
    if resume is not None:
        decoded = _decode_token("crm", resume)
        if decoded is None:
            return _bad_request("invalid resume token")
        start = decoded
    end = start + count
    body: dict[str, Any] = {"items": data.ACCOUNTS[start:end]}
    if end < len(data.ACCOUNTS):
        body["continuation"] = {"next": {"resume": _encode_token("crm", end)}}
    return body


# Link header: ?per=N, then follow `Link: <url>; rel="next"` until it is absent.
@app.get("/shop/api/purchases.json")
def orders_purchases(
    request: Request,
    per: int = Query(10, ge=1, le=MAX_PAGE_SIZE),
    page_info: str | None = None,
    x_shop_token: str | None = Header(None),
) -> Any:
    _check_key(x_shop_token)
    start = 0
    if page_info is not None:
        decoded = _decode_token("shop", page_info)
        if decoded is None:
            return _bad_request("invalid page_info")
        start = decoded
    end = start + per
    response = JSONResponse({"purchases": data.PURCHASES[start:end]})
    if end < len(data.PURCHASES):
        # Rebuild the query string so a repeated `per` (a known CDK quirk) collapses to one value.
        next_url = request.url.remove_query_params(["per", "page_info"]).include_query_params(
            per=per, page_info=_encode_token("shop", end)
        )
        response.headers["Link"] = f'<{next_url}>; rel="next"'
    return response


# Offset: ?take=N&skip=M; the body carries a `total_cases` count. The last page is short.
@app.get("/helpdesk/api/cases")
def tickets_cases(
    take: int = Query(10, ge=1, le=MAX_PAGE_SIZE),
    skip: int = Query(0, ge=0),
    x_helpdesk_key: str | None = Header(None),
) -> Any:
    _check_key(x_helpdesk_key)
    return {"cases": data.CASES[skip : skip + take], "total_cases": len(data.CASES)}


# Continuation token: ?batch=N&token=<t>; meta.continuation_token is null when done.
@app.get("/internal/v2/reports/shipments")
def internal_shipments(
    batch: int = Query(10, ge=1, le=MAX_PAGE_SIZE),
    token: str | None = None,
    x_internal_auth: str | None = Header(None),
) -> Any:
    _check_key(x_internal_auth)
    start = 0
    if token is not None:
        decoded = _decode_token("int", token)
        if decoded is None:
            return _bad_request("invalid token")
        start = decoded
    rows = data.SHIPMENTS[start : start + batch]
    # A token follows every full page, so when the total is an exact multiple of the batch size
    # the client gets one extra, empty page with a null token (CONTRACT.md).
    next_token = _encode_token("int", start + batch) if len(rows) == batch else None
    return {"result": {"payload": {"rows": rows}}, "meta": {"continuation_token": next_token}}
