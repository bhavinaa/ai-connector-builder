"""A tiny stand-in for the mock_billing target (see mock_api/CONTRACT.md).

Used only by the integration tests, so they don't depend on the full mock API.
"""

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse

PATRONS = [
    {
        "patron_ref": f"pat_{i:04d}",
        "amount_minor": 1000 + i,
        "signup_epoch": 1_700_000_000 + i,
        "standing": "active",
    }
    for i in range(1, 24)
]

app = FastAPI()


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/billing/v1/patrons")
def patrons(
    max_items: int = 10,
    after_token: str | None = None,
    authorization: str | None = Header(default=None),
):
    if authorization != "Bearer test-key":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    start = 0
    if after_token:
        ids = [p["patron_ref"] for p in PATRONS]
        start = ids.index(after_token) + 1 if after_token in ids else len(PATRONS)
    page = PATRONS[start : start + max_items]
    return {"entries": page, "more_available": start + max_items < len(PATRONS)}


# A Link-header paginated list (like mock_orders), used to check raw header capture.
ITEMS = [{"item_no": i} for i in range(1, 8)]


@app.get("/links/items")
def link_items(per: int = 3, page: int = 1, x_shop_token: str | None = Header(default=None)):
    if x_shop_token != "test-key":
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    start = (page - 1) * per
    headers = {}
    if start + per < len(ITEMS):
        headers["Link"] = f'</links/items?per={per}&page={page + 1}>; rel="next"'
    return JSONResponse({"purchases": ITEMS[start : start + per]}, headers=headers)


@app.get("/forever")
def forever(authorization: str | None = Header(default=None)):
    """Always says there is another page: a connector following it never stops."""
    return {"entries": [{"patron_ref": "pat_loop"}], "more_available": True}
