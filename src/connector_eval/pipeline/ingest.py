"""Ingest: load the docs text given to the model, trimming large OpenAPI specs.

The trimmed text is saved with every trial, because trimming can remove or reveal the answer
(architecture §3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from connector_eval.types import REPO_ROOT, ApiConfig


@dataclass
class Docs:
    text: str
    format: str  # "openapi", "markdown", "html" or "text"
    tokens: int  # rough estimate: 1 token ~ 4 characters


def estimate_tokens(text: str) -> int:
    return len(text) // 4


def load_docs(cfg: ApiConfig) -> Docs:
    """Read `cfg.docs_path`; an OpenAPI spec is trimmed to `cfg.endpoint`."""
    path = REPO_ROOT / cfg.docs_path  # an absolute docs_path is used as-is
    text = path.read_text()
    spec = _parse_openapi(path, text)
    if spec is not None:
        text = yaml.safe_dump(trim_openapi(spec, cfg.endpoint), sort_keys=False, width=100)
        fmt = "openapi"
    elif path.suffix.lower() in (".md", ".markdown"):
        fmt = "markdown"
    elif path.suffix.lower() in (".html", ".htm"):
        fmt = "html"
    else:
        fmt = "text"
    return Docs(text=text, format=fmt, tokens=estimate_tokens(text))


def _parse_openapi(path: Path, text: str) -> dict[str, Any] | None:
    if path.suffix.lower() not in (".json", ".yaml", ".yml"):
        return None
    try:
        data = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    except (ValueError, yaml.YAMLError):
        return None
    if isinstance(data, dict) and ("openapi" in data or "swagger" in data):
        return data
    return None


def trim_openapi(spec: dict[str, Any], endpoint: str) -> dict[str, Any]:
    """Keep only what's needed to call `endpoint`: servers, auth, that path's GET operation
    and every component it references (followed through nested `$ref`s)."""
    paths = spec.get("paths") or {}
    if endpoint not in paths:
        raise KeyError(f"endpoint {endpoint!r} not found in OpenAPI spec paths")
    path_item = paths[endpoint]
    if isinstance(path_item.get("$ref"), str):  # a path item can live under components
        path_item = {**(_lookup(spec, path_item["$ref"]) or {}), **path_item}
        path_item.pop("$ref")
    # Path-level `servers` override the top-level ones, so they must be kept.
    keep = ("get", "parameters", "summary", "description", "servers")
    kept_path = {k: v for k, v in path_item.items() if k in keep}

    trimmed: dict[str, Any] = {
        k: spec[k] for k in ("openapi", "swagger", "servers", "host", "basePath") if k in spec
    }
    if "info" in spec:
        trimmed["info"] = {k: spec["info"][k] for k in ("title", "version") if k in spec["info"]}
    if "security" in spec:
        trimmed["security"] = spec["security"]
    trimmed["paths"] = {endpoint: kept_path}

    # Collect referenced components, e.g. "#/components/schemas/Customer".
    wanted: set[str] = set()
    _collect_refs(kept_path, wanted)
    resolved: set[str] = set()
    while wanted - resolved:
        ref = sorted(wanted - resolved)[0]
        resolved.add(ref)
        _collect_refs(_lookup(spec, ref), wanted)

    components: dict[str, Any] = {}
    security_schemes = (spec.get("components") or {}).get("securitySchemes")
    if security_schemes:
        components["securitySchemes"] = security_schemes
    for ref in sorted(resolved):
        parts = ref.lstrip("#/").split("/")
        node = _lookup(spec, ref)
        if node is None:
            continue
        target = trimmed if parts[0] != "components" else components
        if parts[0] == "components":
            parts = parts[1:]
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = node
    if components:
        trimmed["components"] = components
    if "securityDefinitions" in spec:  # Swagger 2
        trimmed["securityDefinitions"] = spec["securityDefinitions"]
    return trimmed


def _collect_refs(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            found.add(ref)
        for value in node.values():
            _collect_refs(value, found)
    elif isinstance(node, list):
        for value in node:
            _collect_refs(value, found)


def _lookup(spec: dict[str, Any], ref: str) -> Any:
    node: Any = spec
    for part in ref.lstrip("#/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")  # JSON-pointer escapes
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node
