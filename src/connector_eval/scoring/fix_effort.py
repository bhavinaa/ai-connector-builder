"""Fix effort (DD-23): how many component-level edits turn a manifest into the reference.

YAML text diffs measure formatting, so instead we compare the few components that decide
whether a connector works and count one edit per differing piece:

- auth: authenticator type and how the key is sent (header name, token format)  -> 1 edit
- request URL: url_base + path                                                  -> 1 edit
- record path: the extractor's field_path                                       -> 1 edit
- paginator: wrong type = 1 + one per parameter the reference sets;
  right type = one per differing parameter (page size, where params go, cursor, stop rule)
- schema: any reference field missing or with a different type                   -> 1 edit
"""

from __future__ import annotations

import re
from typing import Any

from connector_eval.scoring import manifest_parts as mp


def _norm(value: Any) -> Any:
    """Normalize templates so cosmetic differences don't count.

    For example `{{config['x']}}` and `{{ config.x }}` compare equal.
    """
    if isinstance(value, str):
        text = re.sub(r"\s+", "", value)
        text = re.sub(r"config\.(\w+)", r"config['\1']", text)
        return text.replace('"', "'").rstrip("/")
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items() if k != "$parameters"}
    if isinstance(value, list):
        return [_norm(v) for v in value]
    return value


def _auth_key(stream: dict[str, Any]) -> dict[str, Any]:
    auth = mp.authenticator(stream)
    kind = auth.get("type", "NoAuth") if auth else "NoAuth"
    key: dict[str, Any] = {"type": kind}
    if kind == "ApiKeyAuthenticator":
        inject = auth.get("inject_into") or {}
        key["header"] = (inject.get("field_name") or auth.get("header") or "").lower()
        key["inject_into"] = inject.get("inject_into", "header")
        key["token"] = _norm(auth.get("api_token"))
    elif kind == "BearerAuthenticator":
        key["token"] = _norm(auth.get("api_token"))
    elif kind == "BasicHttpAuthenticator":
        key["username"] = _norm(auth.get("username"))
    return key


def _url(stream: dict[str, Any]) -> str:
    req = mp.requester(stream)
    base = str(req.get("url_base", "")).rstrip("/")
    return _norm(base + "/" + str(req.get("path", "")).lstrip("/"))


def _option(opt: dict[str, Any] | None) -> tuple[Any, Any] | None:
    if not opt:
        return None
    return (opt.get("field_name"), opt.get("inject_into"))


def _paginator_params(stream: dict[str, Any]) -> dict[str, Any]:
    """The paginator settings that change behaviour, flattened to comparable values."""
    pag = mp.paginator(stream)
    if pag is None:
        return {}
    strategy = pag.get("pagination_strategy") or {}
    params = {
        "page_size": strategy.get("page_size"),
        "page_size_option": _option(pag.get("page_size_option")),
        "page_token_option": _option(pag.get("page_token_option")),
        "cursor_value": _norm(strategy.get("cursor_value")),
        "stop_condition": _norm(strategy.get("stop_condition")),
        "start_from_page": strategy.get("start_from_page"),
    }
    return {k: v for k, v in params.items() if v is not None}


def _schema_fields(stream: dict[str, Any]) -> dict[str, Any]:
    schema = mp.declared_schema(stream) or {}
    out = {}
    for name, spec in (schema.get("properties") or {}).items():
        types = spec.get("type") if isinstance(spec, dict) else None
        types = [types] if isinstance(types, str) else list(types or [])
        out[name] = sorted(t for t in types if t != "null")
    return out


def edit_breakdown(manifest: dict, reference: dict) -> dict[str, int]:
    """Edits needed per component (all zero means equivalent on the components that matter)."""
    ref = mp.first_stream(reference)
    got = mp.first_stream(manifest, ref.get("name"))

    edits = {
        "auth": int(_auth_key(got) != _auth_key(ref)),
        "request_url": int(_url(got) != _url(ref)),
        "record_path": int(mp.record_path(got) != mp.record_path(ref)),
        "paginator": 0,
        "schema": 0,
    }

    ref_params, got_params = _paginator_params(ref), _paginator_params(got)
    if mp.pagination_style(got) != mp.pagination_style(ref):
        edits["paginator"] = 1 + len(ref_params)
    else:
        edits["paginator"] = sum(
            1 for k in set(ref_params) | set(got_params) if ref_params.get(k) != got_params.get(k)
        )

    ref_fields, got_fields = _schema_fields(ref), _schema_fields(got)
    if any(got_fields.get(name) != types for name, types in ref_fields.items()):
        edits["schema"] = 1
    return edits


def count_edits(manifest: dict, reference: dict) -> int:
    """Total component-level edits to turn `manifest` into `reference`."""
    return sum(edit_breakdown(manifest, reference).values())
