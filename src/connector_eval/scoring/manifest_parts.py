"""Read the key components out of an Airbyte low-code manifest.

Scoring, trust checks and fix-effort all need the same few pieces of a manifest (paginator,
record path, auth, schema, primary key). Manifests can spread these across `definitions` and
`$ref` links, so this module resolves the refs first and then picks the pieces out.
"""

from __future__ import annotations

import copy
from typing import Any

# Paginator strategy type -> the pagination style name used in facts and ApiConfig.
STRATEGY_TO_STYLE = {
    "OffsetIncrement": "offset",
    "PageIncrement": "page_number",
    "CursorPagination": "cursor",
}


def resolve_refs(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the manifest with every `$ref: "#/a/b"` replaced by its target.

    Sibling keys next to a `$ref` override the referenced values, like the CDK does.
    """

    def lookup(path: str) -> Any:
        node: Any = manifest
        for part in path.lstrip("#/").split("/"):
            node = node[part]
        return node

    def walk(node: Any, depth: int = 0) -> Any:
        if depth > 50:  # guard against circular refs
            return node
        if isinstance(node, dict):
            if isinstance(node.get("$ref"), str) and node["$ref"].startswith("#/"):
                try:
                    target = copy.deepcopy(lookup(node["$ref"]))
                except (KeyError, TypeError):
                    target = {}
                overrides = {k: v for k, v in node.items() if k != "$ref"}
                merged = {**walk(target, depth + 1), **overrides}
                return walk(merged, depth + 1)
            return {k: walk(v, depth + 1) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, depth + 1) for v in node]
        return node

    return walk(manifest)


def first_stream(manifest: dict[str, Any], name: str | None = None) -> dict[str, Any]:
    """The stream called `name` if given and present, else the first stream (or {})."""
    streams = resolve_refs(manifest or {}).get("streams") or []
    streams = [s for s in streams if isinstance(s, dict)]
    if name:
        for s in streams:
            if s.get("name") == name:
                return s
    return streams[0] if streams else {}


def _retriever(stream: dict[str, Any]) -> dict[str, Any]:
    return stream.get("retriever") or {}


def requester(stream: dict[str, Any]) -> dict[str, Any]:
    return _retriever(stream).get("requester") or {}


def paginator(stream: dict[str, Any]) -> dict[str, Any] | None:
    """The paginator block, or None when the stream has no real paginator."""
    pag = _retriever(stream).get("paginator")
    if not pag or pag.get("type") == "NoPagination":
        return None
    return pag


def pagination_style(stream: dict[str, Any]) -> str:
    """Map the manifest's paginator to a style name: none, offset, page_number, cursor."""
    pag = paginator(stream)
    if pag is None:
        return "none"
    strategy = (pag.get("pagination_strategy") or {}).get("type", "")
    return STRATEGY_TO_STYLE.get(strategy, "other")


def record_path(stream: dict[str, Any]) -> list[str]:
    """The extractor's field_path, e.g. ["data"]; [] means the body itself is the list."""
    selector = _retriever(stream).get("record_selector") or {}
    path = (selector.get("extractor") or {}).get("field_path") or []
    return [str(p) for p in path]


def authenticator(stream: dict[str, Any]) -> dict[str, Any]:
    return requester(stream).get("authenticator") or {}


def primary_key(stream: dict[str, Any]) -> str | None:
    """First primary-key field as a dotted path, if the stream declares one.

    Airbyte allows "id", ["id", "org"] (two top-level keys; we use the first) and
    [["id", "record_id"]] (one nested key, returned as "id.record_id").
    """
    pk = stream.get("primary_key")
    if isinstance(pk, list) and pk:
        pk = pk[0]
    if isinstance(pk, list):
        pk = ".".join(str(part) for part in pk)
    return pk if isinstance(pk, str) and pk else None


def declared_schema(stream: dict[str, Any]) -> dict[str, Any] | None:
    """The inline JSON schema of the stream, if it has one."""
    loader = stream.get("schema_loader") or {}
    if isinstance(loader, list):  # a stream may list several loaders; use the first inline one
        loader = next((x for x in loader if x.get("type") == "InlineSchemaLoader"), {})
    schema = loader.get("schema")
    return schema if isinstance(schema, dict) else None


def added_fields(stream: dict[str, Any]) -> list[str]:
    """Dotted names of fields the stream adds or overwrites with AddFields transformations."""
    names = []
    for transformation in stream.get("transformations") or []:
        if isinstance(transformation, dict) and transformation.get("type") == "AddFields":
            for added in transformation.get("fields") or []:
                path = added.get("path") or []
                if path:
                    names.append(".".join(str(p) for p in path))
    return names
