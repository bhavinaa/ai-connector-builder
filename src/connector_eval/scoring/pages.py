"""Read pagination signals out of the raw responses the runner captured.

No ground truth is used here: the trust checks rely on these helpers, so they only look at
what any API response would show (a "has more" flag, a next link or cursor, a short page).

`RunResult.responses` holds one dict per HTTP response. Either shape is accepted:
`{"url": ..., "status": ..., "headers": {...}, "body": <dict or JSON text>}`, or the parsed
body on its own.
"""

from __future__ import annotations

import json
import re
from typing import Any

# Keys that usually carry a "more pages?" boolean.
_MORE_FLAG = re.compile(r"(has_?more|more_?available|has_?next|more)$", re.IGNORECASE)
# Keys that usually carry the next cursor/token/link (null or missing means "no more").
_NEXT_KEY = re.compile(r"(next|continuation|cursor|token)", re.IGNORECASE)
# Keys that usually carry a total record count.
_TOTAL_KEY = re.compile(
    r"^(total|count|total_?count|total_?\w+|\w+_total|record_?count)$", re.IGNORECASE
)


def body_of(response: dict[str, Any]) -> Any:
    """The parsed JSON body of one captured response."""
    body = response.get("body", response) if isinstance(response, dict) else response
    if isinstance(body, (str, bytes)):
        try:
            return json.loads(body)
        except ValueError:
            return None
    return body


def headers_of(response: dict[str, Any]) -> dict[str, str]:
    """Response headers with lower-cased names ({} when not captured)."""
    headers = response.get("headers") if isinstance(response, dict) and "body" in response else {}
    return {str(k).lower(): str(v) for k, v in (headers or {}).items()}


def page_records(body: Any) -> list[Any]:
    """The records on one page: the longest list of objects anywhere in the body."""
    if isinstance(body, list):
        return body
    best: list[Any] = []

    def walk(node: Any) -> None:
        nonlocal best
        if isinstance(node, dict):
            for value in node.values():
                if isinstance(value, list):
                    if (not best or len(value) > len(best)) and all(
                        isinstance(v, dict) for v in value
                    ):
                        best = value
                else:
                    walk(value)

    walk(body)
    return best


def _scan_scalars(body: Any, depth: int = 0):
    """Yield (key, value) for every key in the body, skipping into record lists."""
    if not isinstance(body, dict) or depth > 6:
        return
    for key, value in body.items():
        yield key, value
        if isinstance(value, dict):
            yield from _scan_scalars(value, depth + 1)


def says_more(response: dict[str, Any]) -> bool | None:
    """Does this response say another page exists? True, False, or None when it doesn't say.

    Checked in order: an explicit boolean flag, a Link header, a next cursor/token field.
    """
    body = body_of(response)
    for key, value in _scan_scalars(body):
        if isinstance(value, bool) and _MORE_FLAG.search(key):
            return value

    link = headers_of(response).get("link")
    if link is not None:
        return 'rel="next"' in link or "rel=next" in link

    token_seen: bool | None = None
    for key, value in _scan_scalars(body):
        if _NEXT_KEY.search(key) and not isinstance(value, bool):
            if value in (None, "", {}, []):
                token_seen = token_seen or False
            elif isinstance(value, (str, int, dict)):
                return True
    return token_seen


def terminal_page_reached(responses: list[dict[str, Any]], page_size: int) -> bool | None:
    """Did the read end on a page that signals "this is the last page"?

    The last page is terminal when it says so explicitly, when earlier pages had a next
    link/cursor and the last one dropped it, or (when nothing is said) when it is shorter than
    the pages before it (or than `page_size` for a single-page read). Returns None when no
    responses were captured.
    """
    if not responses:
        return None
    last, earlier = responses[-1], responses[:-1]
    more = says_more(last)
    if more is not None:
        return not more
    if any(says_more(r) for r in earlier):
        return True  # the "more" signal disappeared on the last page
    size = observed_page_size(earlier, page_size) if earlier else page_size
    return len(page_records(body_of(last))) < size


def reported_total(responses: list[dict[str, Any]]) -> int | None:
    """A total-count field the API reports (from the first response that has one)."""
    for response in responses:
        body = body_of(response)
        if not isinstance(body, dict):
            continue
        for key, value in _scan_scalars(body):
            if isinstance(value, int) and not isinstance(value, bool) and _TOTAL_KEY.match(key):
                return value
    return None


def observed_page_size(responses: list[dict[str, Any]], default: int) -> int:
    """The largest number of records seen on one page, or `default` if none were captured."""
    sizes = [len(page_records(body_of(r))) for r in responses]
    return max(sizes) if sizes and max(sizes) > 0 else default
